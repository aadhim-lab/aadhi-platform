"""Aadhi multi-model router.

Modes a user can pick everywhere (web app, desktop, mobile, agents):

* ``auto``      Fastest healthy model that is good enough for the question.
* ``aadhi``     "Aadhi Universe" (formerly Aadhi LLM): classify the question, send it to the expert model for that
                kind of work (e.g. writing/formatting, code, deep reasoning, analysis),
                fall back across providers, and for deep questions optionally blend two
                experts and merge their answers.
* ``claude`` / ``openai`` / ``deepseek`` / ``ollama_cloud`` / ``local``  Stay on one provider; the router
                still picks that provider's fast or deep model for the question.
* ``<provider>:<model-id>``  One exact model.

Failures before the first token fall through to the next candidate, and a provider
that keeps failing is skipped for a short cool-down, so one slow or broken provider
no longer surfaces as "502 Model request failed".
"""
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from . import ai_budget, ai_providers
from .ai_providers import ProviderError

log = logging.getLogger("aadhi.ai_router")

# --------------------------------------------------------------- catalogue --

# Tier defaults; each can be overridden with AADHI_<PROVIDER>_<TIER>_MODEL.
DEFAULT_MODELS = {
    # Deep tiers stop at Sonnet and Sol to keep the prepaid credit for many requests; Opus or Astra
    # can still be set with AADHI_ANTHROPIC_DEEP_MODEL / AADHI_OPENAI_DEEP_MODEL.
    "claude": {"fast": "claude-haiku-5-5", "balanced": "claude-sonnet-5-5", "deep": "claude-sonnet-5-5"},
    "openai": {"fast": "gpt-6-luna", "balanced": "gpt-6.1-terra", "deep": "gpt-6.2-sol"},
    "deepseek": {"fast": "deepseek-flash", "balanced": "deepseek-flash", "deep": "deepseek-v4-pro"},
    # Open models served by Ollama Cloud (names as listed by https://ollama.com/api/tags).
    "ollama_cloud": {"fast": "deepseek-v4.1-flash", "balanced": "gemma4:31b", "deep": "nemotron-3-super:120b"},
    # Aadhi-hosted Ollama. Every tier defaults to AADHI_AI_MODEL; AADHI_LOCAL_<TIER>_MODEL picks a
    # separate local model per tier, e.g. qwen3-coder for code or deepseek-r1 for reasoning.
    "local": {"fast": None, "balanced": None, "deep": None},
}
PROVIDERS = ("claude", "openai", "deepseek", "ollama_cloud", "local")
VISION = {"claude", "openai"}

UNIVERSE_NAME = "Aadhi Universe"
UNIVERSE_MODEL = "aadhi-universe"  # model id shown in routes and on the OpenAI-compatible API

TASKS = {
    "quick": "Quick answer",
    "writing": "Writing & formatting",
    "code": "Coding",
    "creative": "Stories and videos",
    "reasoning": "Deep reasoning",
    "analysis": "Document & data analysis",
    "research": "Web research",
    "translation": "Translation",
}

# Expert table for Aadhi Universe: (provider, tier) in preference order per task.
# Cost first: everyday work goes to the low-cost models (DeepSeek Flash, Claude Haiku, GPT Luna);
# Sonnet and Sol are kept for code and hard reasoning. Then open models on Ollama Cloud, then the
# Aadhi-hosted model, which also takes over when a provider's spending cap is reached (ai_budget).
EXPERTS = {
    "quick": [("deepseek", "fast"), ("openai", "fast"), ("claude", "fast"), ("ollama_cloud", "fast"), ("local", "fast")],
    "writing": [("claude", "fast"), ("deepseek", "fast"), ("openai", "fast"), ("ollama_cloud", "balanced"), ("local", "balanced")],
    "code": [("deepseek", "deep"), ("claude", "deep"), ("openai", "deep"), ("ollama_cloud", "deep"), ("local", "deep")],
    "creative": [("deepseek", "balanced"), ("claude", "balanced"), ("openai", "balanced"), ("ollama_cloud", "balanced"), ("local", "balanced")],
    "reasoning": [("deepseek", "deep"), ("openai", "deep"), ("claude", "deep"), ("ollama_cloud", "deep"), ("local", "deep")],
    "analysis": [("deepseek", "fast"), ("claude", "fast"), ("openai", "fast"), ("ollama_cloud", "balanced"), ("local", "balanced")],
    "research": [("deepseek", "fast"), ("claude", "fast"), ("openai", "fast"), ("ollama_cloud", "fast"), ("local", "fast")],
    "translation": [("openai", "fast"), ("claude", "fast"), ("deepseek", "fast"), ("ollama_cloud", "balanced"), ("local", "balanced")],
}
# Auto mode: speed first, but keep a stronger tier for hard work.
AUTO_TIER = {"quick": "fast", "writing": "fast", "translation": "fast", "research": "fast",
             "analysis": "balanced", "code": "balanced", "reasoning": "balanced", "creative": "balanced"}
EFFORT = {"quick": "low", "writing": "low", "translation": "low", "research": "low",
          "analysis": "medium", "code": "medium", "reasoning": "high", "creative": "medium"}

STYLE = {
    "quick": "Answer directly in a few sentences unless more detail is requested.",
    "writing": "You are an expert editor. Produce clean, well-structured Markdown: clear headings, short paragraphs, "
               "bullets and tables where they help. When asked to format or rewrite, return the finished document only.",
    "code": "You are a senior software engineer. Give working, complete code in fenced blocks with the language named, "
            "then a short explanation. Point out edge cases and security issues.",
    "reasoning": "Think the problem through carefully. Show the key steps, check your result, then state the final answer clearly.",
    "analysis": "Analyse the supplied material. Lead with the key findings, support them with specific figures or quotes "
                "from the sources, and use tables where they make comparisons clearer. Say when the material does not cover something.",
    "creative": "Think like an experienced film writer: find the idea behind the words, then write short, vivid and concrete lines. Return exactly the format that is asked for.",
    "research": "Use the supplied web results. Cite sources inline as [1], [2] matching their numbers, and say when results disagree or are missing.",
    "translation": "Translate faithfully, keep formatting, and note any phrase with no direct equivalent.",
}


def _env_name(provider):
    return "ANTHROPIC" if provider == "claude" else provider.upper()


def model_for(provider, tier):
    if provider == "local":
        default = os.environ.get("AADHI_AI_MODEL", "qwen3:8b")
        return os.environ.get(f"AADHI_LOCAL_{tier.upper()}_MODEL", "").strip() or default
    override = os.environ.get(f"AADHI_{_env_name(provider)}_{tier.upper()}_MODEL", "").strip()
    return override or DEFAULT_MODELS[provider][tier]


def configured_providers():
    return [p for p in PROVIDERS if ai_providers.provider_config(p)]


def cloud_configured():
    return any(p != "local" for p in configured_providers())


# ------------------------------------------------------------ classifier ----

_CODE = re.compile(r"```|\b(code|function|bug|error|stack ?trace|exception|compile|python|javascript|typescript|java\b|golang|rust|sql|regex|"
                   r"api|html|css|react|flutter|dart|kotlin|swift|docker|kubernetes|refactor|unit test|debug|script|algorithm)\b", re.I)
_WRITE = re.compile(r"\b(format|reformat|rewrite|proofread|polish|draft|write (an?|the|me)|email|letter|essay|blog|resume|cv|cover letter|"
                    r"document|documentation|report|summar(y|ise|ize)|bullet|table|memo|proposal|tone|grammar|copy ?write)\b", re.I)
_REASON = re.compile(r"\b(prove|proof|derive|calculate|solve|equation|integral|probability|optimi[sz]e|strategy|step by step|"
                     r"trade-?offs?|architect(ure)?|design a|plan for|why does|compare .* and|pros and cons|root cause|complex|in depth|deep dive)\b", re.I)
# Word problems: two or more numbers plus a quantity question ("A shop sells 3 pens for ₹45...how much for 8?").
_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
_WORD_PROBLEM = re.compile(r"\b(how (many|much|long|far|old)|what (is|was|will be) the (total|cost|price|speed|average|ratio|share|profit|loss|interest|time)|"
                           r"total|altogether|in all|each|per|percent(age)?|average|ratio|profit|loss|discount|interest|remaining|left over|"
                           r"faster|slower|older|younger|split|share|divide|twice|thrice|half)\b|%|₹|\$", re.I)
_RESEARCH = re.compile(r"\b(latest|today|current|news|price of|stock price|weather|this week|recent|2025|2026|2027|who won|release date|search)\b", re.I)
_TRANSLATE = re.compile(r"\b(translate|translation|in (hindi|tamil|telugu|kannada|malayalam|marathi|bengali|french|spanish|german|arabic|chinese|japanese))\b", re.I)


def _word_problem(text):
    return len(_NUMBER.findall(text)) >= 2 and len(text) >= 40 and bool(_WORD_PROBLEM.search(text))


def classify(prompt, *, has_sources=False):
    """Cheap, instant task classifier; no model call on the hot path."""
    text = prompt or ""
    if _TRANSLATE.search(text):
        return "translation"
    if _CODE.search(text):
        return "code"
    if has_sources:
        return "analysis"
    if _REASON.search(text) or len(text) > 2500:
        return "reasoning"
    if _WRITE.search(text):
        return "writing"
    if _word_problem(text):
        return "reasoning"
    if _RESEARCH.search(text):
        return "research"
    return "quick"


# ---------------------------------------------------------------- health ----

class _Health:
    """Per-provider circuit breaker plus latency average used by Auto mode."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = {}

    def _get(self, provider):
        return self.state.setdefault(provider, {"failures": 0, "open_until": 0.0, "latency": None, "ok": 0, "errors": 0, "last_error": None})

    def available(self, provider):
        with self.lock:
            return self._get(provider)["open_until"] <= time.monotonic()

    def success(self, provider, first_token_seconds):
        with self.lock:
            s = self._get(provider)
            s["failures"] = 0
            s["open_until"] = 0.0
            s["ok"] += 1
            s["latency"] = first_token_seconds if s["latency"] is None else 0.7 * s["latency"] + 0.3 * first_token_seconds

    def failure(self, provider, error):
        with self.lock:
            s = self._get(provider)
            s["failures"] += 1
            s["errors"] += 1
            s["last_error"] = str(error)[:200]
            if s["failures"] >= 3:
                s["open_until"] = time.monotonic() + min(300, 30 * s["failures"])

    def latency(self, provider):
        with self.lock:
            return self._get(provider)["latency"]

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            return {p: {"healthy": s["open_until"] <= now, "avg_first_token_ms": None if s["latency"] is None else round(s["latency"] * 1000),
                        "ok": s["ok"], "errors": s["errors"]} for p, s in self.state.items()}


health = _Health()


# ------------------------------------------------------------- selection ----

def modes():
    providers = configured_providers()
    options = [
        {"id": "auto", "label": "Auto", "description": "Fastest model that fits each question."},
        {"id": "aadhi", "label": UNIVERSE_NAME, "description": "One Aadhi model over Claude, GPT, DeepSeek and open models: the expert model for each task, "
                                                           "with fallback across providers; blends experts for deep questions."},
    ]
    for p in providers:
        fast, deep = model_for(p, "fast"), model_for(p, "deep")
        options.append({"id": p, "label": ai_providers.PROVIDER_LABELS[p],
                        "description": "Fast: " + fast + (" · Deep: " + deep if deep != fast else "")})
    return options


def candidates(mode, task, *, need_vision=False, allow_cloud=True):
    """Ordered (provider, model, effort) list for a request.

    ``local`` mode and ``allow_cloud=False`` keep the request on Aadhi-hosted models only.
    """
    if mode == "local":
        allow_cloud = False
    available = [p for p in configured_providers() if (allow_cloud or p == "local") and (not need_vision or p in VISION or p == "local")]
    if mode and ":" in mode:
        provider, model = mode.split(":", 1)
        if provider not in available:
            raise ValueError("Cloud models are turned off for your organization" if not allow_cloud and provider != "local" else "Model provider is not available")
        if not re.fullmatch(r"[A-Za-z0-9._:\-/]{1,120}", model):
            raise ValueError("Invalid model id")
        allowed = {model_for(provider, t) for t in ("fast", "balanced", "deep")}
        allowed |= {m.strip() for m in os.environ.get(f"AADHI_{_env_name(provider)}_EXTRA_MODELS", "").split(",") if m.strip()}
        if model not in allowed:
            raise ValueError("Model not allowed")
        primary = [(provider, model, EFFORT[task])]
        return primary + [c for c in candidates("aadhi", task, need_vision=need_vision, allow_cloud=allow_cloud) if c[:2] != primary[0][:2]]
    effort = EFFORT[task]
    if mode in PROVIDERS:
        if mode not in available:
            raise ValueError("Cloud models are turned off for your organization" if not allow_cloud and mode != "local" else "Model provider is not available")
        tier = "deep" if task in ("code", "reasoning") else AUTO_TIER[task]
        first = [(mode, model_for(mode, tier), effort)]
        if tier != "fast":
            first.append((mode, model_for(mode, "fast"), "low"))
        rest = [c for c in candidates("auto", task, need_vision=need_vision, allow_cloud=allow_cloud) if c[0] != mode]
        return _local_for_task(_dedupe(first + rest), task)
    if mode in (None, "", "auto"):
        tier = AUTO_TIER[task]
        # Cheapest model first (output price), then the fastest; the Aadhi-hosted model last.
        ranked = sorted(available, key=lambda p: (p == "local", _price_band(p, tier),
                                                  health.latency(p) if health.latency(p) is not None else _prior_latency(p, tier)))
        return _local_for_task(_dedupe([(p, model_for(p, tier), effort) for p in ranked]), task)
    if mode == "aadhi":
        ordered = [(p, model_for(p, tier), effort) for p, tier in EXPERTS[task] if p in available]
        return _local_for_task(_dedupe(ordered + [(p, model_for(p, "fast"), "low") for p in available]), task)
    raise ValueError("Unknown model mode")


def _price_band(provider, tier):
    """0 for low-cost models (under $2 per million output tokens), 1 for mid, 2 for premium."""
    if provider == "local":
        return 0
    out = ai_budget.price(provider, model_for(provider, tier))[1]
    return 0 if out <= 2 else 1 if out <= 6 else 2


def local_model_for_task(task):
    """A specialist Aadhi-hosted model for this kind of work (AADHI_LOCAL_CODE_MODEL, ..._REASONING_MODEL...), if set."""
    return os.environ.get(f"AADHI_LOCAL_{(task or '').upper()}_MODEL", "").strip() or None


def _local_for_task(plan, task):
    special = local_model_for_task(task)
    if not special:
        return plan
    return _dedupe([(p, special if p == "local" else m, e) for p, m, e in plan])


def _prior_latency(provider, tier):
    # Rough first-token priors (seconds) before we have measurements.
    base = {"deepseek": 0.8, "openai": 0.9, "claude": 1.0, "ollama_cloud": 1.2, "local": 30.0}[provider]
    return base * {"fast": 1, "balanced": 1.6, "deep": 3}[tier]


def _dedupe(items):
    seen, out = set(), []
    for item in items:
        if item[:2] not in seen:
            seen.add(item[:2])
            out.append(item)
    return out


# --------------------------------------------------------------- running ----

def _timeouts(provider):
    if provider == "local":
        return float(os.environ.get("AADHI_LOCAL_TIMEOUT_SECONDS", "180"))
    return float(os.environ.get("AADHI_CLOUD_TIMEOUT_SECONDS", "60"))


def stream(messages, *, mode="auto", task=None, images=None, max_tokens=8000, deep=False, allow_cloud=True, tenant=None):
    """Yield events: {"type":"route",...}, {"type":"text","text":...}, {"type":"done",...}.

    Tries each candidate until one produces output. Raises ProviderError if all fail.
    """
    from . import accounts
    accounts.require_plan(ai_budget.current_tenant(tenant))
    prompt = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    task = task or classify(prompt)
    if task not in TASKS:
        task = "quick"
    style = {"role": "system", "content": STYLE[task]}
    full = [m for m in messages if m["role"] == "system"] + [style] + [m for m in messages if m["role"] != "system"]
    plan = candidates(mode, task, need_vision=bool(images), allow_cloud=allow_cloud)
    if not plan:
        raise ProviderError("No AI model is configured on the server", retryable=False)
    # Providers past a spending cap are skipped (the Aadhi-hosted model has no per-token cost).
    capped = {p for p in {c[0] for c in plan} if ai_budget.blocked(p, tenant)}
    if capped and any(c[0] not in capped for c in plan):
        plan = [c for c in plan if c[0] not in capped]
    if mode == "aadhi" and deep and task in ("reasoning", "code", "analysis"):
        experts = [c for c in plan if health.available(c[0])]
        distinct = []
        for c in experts:
            if c[0] not in {d[0] for d in distinct} and c[0] != "local":
                distinct.append(c)
        if len(distinct) >= 2:
            yield from _blend(full, distinct[:2], plan, task, images, max_tokens, tenant)
            return
    errors = []
    # Healthy providers first; ones in cool-down are still tried last rather than failing outright.
    plan = [c for c in plan if health.available(c[0])] + [c for c in plan if not health.available(c[0])]
    for provider, model, effort in plan:
        started = time.monotonic()
        produced = False
        try:
            sent, limit = (fit_local(full, task), local_max_tokens(task, max_tokens)) if provider == "local" else (full, max_tokens)
            for text in ai_providers.stream(provider, model, sent, images=images if provider in VISION or provider == "local" else None,
                                            max_tokens=limit, effort=effort, timeout=_timeouts(provider), tenant=tenant):
                if not produced:
                    produced = True
                    health.success(provider, time.monotonic() - started)
                    yield {"type": "route", "provider": provider, "model": model, "task": task, "task_label": TASKS[task],
                           "mode": mode or "auto", "fallbacks": len(errors)}
                yield {"type": "text", "text": text}
            if not produced:
                raise ProviderError("Empty model response")
            yield {"type": "done", "provider": provider, "model": model, "task": task, "ms": round((time.monotonic() - started) * 1000)}
            return
        except ProviderError as exc:
            if produced:
                # Mid-answer failure: keep what the user already has and say so.
                health.failure(provider, exc)
                yield {"type": "text", "text": "\n\n_The answer was cut off by a model error. Ask again to continue._"}
                yield {"type": "done", "provider": provider, "model": model, "task": task, "partial": True,
                       "ms": round((time.monotonic() - started) * 1000)}
                return
            health.failure(provider, exc)
            errors.append(f"{provider}/{model}: {exc}")
            if not exc.retryable:
                continue
    raise ProviderError("All AI models failed: " + " | ".join(errors)[:900])


SOURCE_MARK = "Sources for this question"


# On CPU the model writes about 10-12 tokens a second, so a 700-token summary alone took ~60 s.
LOCAL_BRIEF = ("You are running on Aadhi's own servers, where long answers are slow. Keep the answer under about "
               "200 words: lead with the key points as short bullets, unless the user explicitly asks for more detail.")
LOCAL_LONG_TASKS = ("code", "writing", "translation", "creative")


def local_max_tokens(task, max_tokens):
    """Cap output on the CPU model for summaries and Q&A; code, writing and translation keep the caller's limit."""
    if task in LOCAL_LONG_TASKS:
        return max_tokens
    try:
        cap = max(200, int(os.environ.get("AADHI_LOCAL_MAX_TOKENS", "900")))
    except ValueError:
        cap = 900
    return min(max_tokens, cap)


def fit_local(messages, task=None):
    """Keep prompts for the Aadhi-hosted CPU model short enough to answer quickly.

    Measured on the 8-core CPU servers: the model reads about 55 prompt tokens a second, so a
    2,200-token page took ~40 s before the first word. Fetched pages, files and search results are
    cut to AADHI_LOCAL_SOURCE_CHARS in total (default 3,500 characters, under 1,000 tokens); cloud
    models still get the full text. Summaries and Q&A are also asked to stay short (see LOCAL_BRIEF).
    """
    try:
        budget = max(1500, int(os.environ.get("AADHI_LOCAL_SOURCE_CHARS", "3500")))
    except ValueError:
        budget = 3500
    out = []
    for m in messages:
        content = m.get("content")
        if m.get("role") == "system" and isinstance(content, str) and content.startswith(SOURCE_MARK) and len(content) > budget:
            m = {**m, "content": _shorten_sources(content, budget)}
        out.append(m)
    if task not in LOCAL_LONG_TASKS:
        last_system = max((i for i, m in enumerate(out) if m.get("role") == "system"), default=-1)
        out.insert(last_system + 1, {"role": "system", "content": LOCAL_BRIEF})
    log.info("local prompt: %d chars, task=%s", sum(len(m["content"]) for m in out if isinstance(m.get("content"), str)), task)
    return out


_SOURCE = re.compile(r"(<source [^>]*>\n)(.*?)(\n</source>)", re.S)


def _shorten_sources(block, budget):
    """Give every source an equal share of the budget, so search results and several files all stay."""
    sources = _SOURCE.findall(block)
    if not sources:
        return block[:budget]
    share = max(500, budget // len(sources))

    def cut(match):
        text = match.group(2)
        return match.group(1) + (text if len(text) <= share else text[:share].rsplit(" ", 1)[0] + " ...") + match.group(3)
    return _SOURCE.sub(cut, block) + ("\n\n[Long sources were shortened for speed. Answer from the parts shown, "
                                      "and say so if the question needs more of the document.]")


def _collect(provider, model, effort, messages, images, max_tokens, tenant=None):
    started = time.monotonic()
    text = "".join(ai_providers.stream(provider, model, messages, images=images if provider in VISION else None,
                                       max_tokens=max_tokens, effort=effort, timeout=_timeouts(provider), tenant=tenant))
    if not text.strip():
        raise ProviderError("Empty model response")
    health.success(provider, time.monotonic() - started)
    return text


def _blend(messages, experts, plan, task, images, max_tokens, tenant=None):
    """Aadhi Universe deep mode: two experts answer in parallel, a third pass merges them."""
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [(c, pool.submit(_collect, c[0], c[1], c[2], messages, images, max_tokens, tenant)) for c in experts]
        drafts = []
        for (provider, model, _), future in futures:
            try:
                drafts.append((provider, model, future.result()))
            except ProviderError as exc:
                health.failure(provider, exc)
    if not drafts:
        yield from stream(messages, mode="auto", task=task, images=images, max_tokens=max_tokens, allow_cloud=True, tenant=tenant)
        return
    if len(drafts) == 1:
        provider, model, text = drafts[0]
        yield {"type": "route", "provider": provider, "model": model, "task": task, "task_label": TASKS[task], "mode": "aadhi", "blend": [model]}
        yield {"type": "text", "text": text}
        yield {"type": "done", "provider": provider, "model": model, "task": task, "ms": round((time.monotonic() - started) * 1000)}
        return
    question = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    merge = [
        {"role": "system", "content": "You are Aadhi Universe's final editor. Two expert models answered the same question. "
                                      "Write one best answer: keep what is correct in either, fix mistakes, resolve disagreements explicitly, "
                                      "and do not mention the drafts or the models."},
        {"role": "user", "content": f"Question:\n{question[:20000]}\n\nDraft A:\n{drafts[0][2][:30000]}\n\nDraft B:\n{drafts[1][2][:30000]}"},
    ]
    names = [d[1] for d in drafts]
    merger = experts[0]
    try:
        produced = False
        for text in ai_providers.stream(merger[0], merger[1], merge, max_tokens=max_tokens, effort="medium", timeout=_timeouts(merger[0]), tenant=tenant):
            if not produced:
                produced = True
                yield {"type": "route", "provider": "aadhi", "model": UNIVERSE_MODEL, "task": task, "task_label": TASKS[task], "mode": "aadhi", "blend": names}
            yield {"type": "text", "text": text}
        if produced:
            yield {"type": "done", "provider": "aadhi", "model": UNIVERSE_MODEL, "task": task, "blend": names, "ms": round((time.monotonic() - started) * 1000)}
            return
    except ProviderError as exc:
        health.failure(merger[0], exc)
    provider, model, text = drafts[0]
    yield {"type": "route", "provider": provider, "model": model, "task": task, "task_label": TASKS[task], "mode": "aadhi", "blend": [model]}
    yield {"type": "text", "text": text}
    yield {"type": "done", "provider": provider, "model": model, "task": task, "ms": round((time.monotonic() - started) * 1000)}


def complete(messages, *, mode="auto", task=None, images=None, max_tokens=8000, deep=False, allow_cloud=True, tenant=None):
    """Non-streaming helper: returns (answer, route)."""
    parts, route = [], {}
    for event in stream(messages, mode=mode, task=task, images=images, max_tokens=max_tokens, deep=deep, allow_cloud=allow_cloud, tenant=tenant):
        if event["type"] == "text":
            parts.append(event["text"])
        elif event["type"] in ("route", "done"):
            route.update({k: v for k, v in event.items() if k != "type"})
    return "".join(parts), route


# -------------------------------------------------- organization policy ----

FREE_MODES = ("auto", "aadhi", "local")


def tenant_policy(tenant=None):
    """The organization's AI settings from ai_plans (model choice, cloud switch, plan).

    Falls back to server defaults where the AI plans module is not installed.
    """
    try:
        from . import ai_plans
        settings = ai_plans.settings_of(tenant) if tenant else None
        if settings is None:
            mode = ai_plans.mode_of()
            return {"default_mode": mode, "allow_cloud": mode != "local", "free": False}
        return {"default_mode": settings["effective_mode"], "allow_cloud": bool(settings["allow_cloud"]),
                "free": ai_plans.plan_of(tenant) == "free"}
    except (ImportError, AttributeError):
        return {"default_mode": os.environ.get("AADHI_AI_DEFAULT_MODE", "auto"), "allow_cloud": True, "free": False}


def resolve_mode(tenant, requested):
    """Apply the organization's policy to a requested mode. Returns (mode, allow_cloud)."""
    policy = tenant_policy(tenant)
    allow_cloud = policy["allow_cloud"]
    mode = requested or policy["default_mode"]
    base = mode.split(":", 1)[0]
    if not allow_cloud and base not in ("auto", "aadhi", "local"):
        raise ValueError("Cloud models are turned off for your organization. An admin can turn them on in AI models & plan.")
    if policy["free"] and base not in FREE_MODES:
        raise ValueError(f"{base.capitalize()} comes with Aadhi Pro. Auto, {UNIVERSE_NAME} and Local are included in your plan.")
    return mode, allow_cloud
