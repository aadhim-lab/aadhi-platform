"""Reliable long-form model output for App Builder.

Large apps (online stores, Android and Flutter projects) used to be written in one
non-streaming model call. On the CPU-hosted open model that call needed more than
the 20-minute limit, the socket timed out and the build failed with "The model did
not finish the app". This module makes every App Builder model call:

* streamed, so no single network read waits for the whole answer (the timeout is
  an idle timeout between tokens, not a limit on the whole app);
* continued when the model stops at its token limit or the connection drops part
  way through, keeping what was already written;
* tried on the next configured model when one provider fails before writing;
* bounded per step, so one runaway call cannot hold a builder forever.

Callers split big apps into steps (one file or a few files per call) and keep a
checkpoint between steps, so a retried or restarted build resumes where it stopped.
"""
import contextvars
import logging
import os
import time

from . import ai_providers
from .ai_providers import ProviderError

_log = logging.getLogger("aadhi.factory")

CONTINUE = ("Your previous answer was cut off by the length limit. Continue exactly where it stopped, starting with "
            "the very next character. Do not repeat anything, do not restart the file and do not add any commentary.")


class GenerationError(Exception):
    """No configured model could produce the requested output."""


# The build step being written, so the text streamed so far survives a worker restart (a deploy):
# a resumed build continues the step instead of asking the model for it again from the start.
_step = contextvars.ContextVar("factory_step", default=None)
SAVE_EVERY = 15.0


class step:
    """with factory_engine.step(checkpoint, "index.html"): the model calls inside keep partial text in the checkpoint."""

    def __init__(self, checkpoint, key):
        self.checkpoint, self.key = checkpoint, key

    def __enter__(self):
        self.token = _step.set(self)
        return self

    def __exit__(self, *exc):
        _step.reset(self.token)
        return False

    def clear(self):
        partial = self.checkpoint.state.get("partial") or {}
        if self.key in partial:
            partial.pop(self.key)
            self._save()

    def resume_text(self):
        return (self.checkpoint.state.get("partial") or {}).get(self.key, "")

    def keep(self, text):
        self.checkpoint.state.setdefault("partial", {})[self.key] = text
        self._save()

    def _save(self):
        try:
            self.checkpoint.save()
        except Exception:  # noqa: BLE001 - saving partial text is best-effort
            _log.warning("Could not save partial App Builder output", exc_info=True)


def _float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def _num_ctx():
    raw = os.environ.get("AADHI_OLLAMA_NUM_CTX")
    if not raw:
        return None
    try:
        return max(2048, min(int(raw), 131072))
    except ValueError:
        return None


def candidates():
    """Ordered (provider, model, cfg, effort) list App Builder writes with.

    Uses the operator's dedicated factory model (AADHI_FACTORY_MODEL) or the paid plan's
    premium route when set; otherwise the organization's model mode through the router
    candidates for coding work; otherwise the private open model.
    """
    from . import ai_gateway, ai_plans, ai_router
    chosen = ai_plans.model_for(os.environ.get("AADHI_FACTORY_MODEL") or None)
    result = []
    if chosen and chosen not in ai_router.ROUTER_MODES and not (":" in chosen and chosen.split(":", 1)[0] in ai_router.ROUTER_MODES[2:]):
        route = ai_gateway.routes().get(chosen)
        if route:
            provider = route["provider"]
            key = os.environ.get(route.get("key_env", "AADHI_AI_API_KEY"), "")
            if provider == "anthropic":
                result.append(("claude", route["model"], {"name": "claude", "key": key, "base": route.get("base_url")}, "medium"))
            elif provider == "openai":
                result.append(("deepseek", route["model"], {"name": "openai-compatible", "key": key, "base": route["base_url"]}, None))
            else:
                result.append(("local", route["model"], {"name": "local", "base": route["base_url"]}, None))
        elif chosen in ai_gateway.available_models():
            provider = os.environ.get("AADHI_AI_PROVIDER", "ollama")
            base = os.environ.get("AADHI_AI_BASE_URL", "http://127.0.0.1:11434")
            key = os.environ.get("AADHI_AI_API_KEY", "")
            if provider == "anthropic":
                result.append(("claude", chosen, {"name": "claude", "key": key, "base": None}, "medium"))
            elif provider == "openai":
                result.append(("deepseek", chosen, {"name": "openai-compatible", "key": key, "base": base}, None))
            else:
                result.append(("local", chosen, {"name": "local", "base": base}, None))
        chosen = None
    if ai_router.cloud_configured():
        policy = ai_router.tenant_policy(_tenant())
        mode = chosen or policy["default_mode"]
        try:
            for provider, model, effort in ai_router.candidates(mode, "code", allow_cloud=policy["allow_cloud"]):
                cfg = ai_providers.provider_config(provider)
                if cfg and (provider, model) not in {(c[0], c[1]) for c in result}:
                    result.append((provider, model, cfg, effort))
        except ValueError:
            pass
    local = ai_providers.provider_config("local")
    default_local = os.environ.get("AADHI_AI_MODEL", "qwen3:8b")
    if local and ("local", default_local) not in {(c[0], c[1]) for c in result}:
        # The model every local server is known to have, as the last resort (a larger local tier
        # model may not be pulled on every server).
        result.append(("local", default_local, local, None))
    if not result:
        raise GenerationError("No AI model is configured for App Builder")
    return result


def _tenant():
    try:
        from .ai_plans import _tenant as current
        return current.get()
    except Exception:  # noqa: BLE001
        return None


def step_tokens(provider):
    """Output budget for one call. The CPU model gets smaller steps that finish well inside its context window."""
    if provider == "local":
        return int(_float("AADHI_FACTORY_LOCAL_STEP_TOKENS", "8192"))
    return int(_float("AADHI_FACTORY_STEP_TOKENS", "32000"))


def _stream_once(candidate, messages, max_tokens, deadline, keep=None):
    provider, model, cfg, effort = candidate
    idle = _float("AADHI_FACTORY_IDLE_TIMEOUT", "600" if provider == "local" else "180")
    meta = {}
    parts = []
    options = {"num_ctx": _num_ctx()} if provider == "local" and _num_ctx() else None
    try:
        for text in ai_providers.stream(provider, model, messages, max_tokens=max_tokens, effort=effort, timeout=idle,
                                        meta=meta, cfg=cfg, options=options):
            parts.append(text)
            if keep and time.monotonic() - keep[1] > SAVE_EVERY:
                keep[0]("".join(parts))
                keep[1] = time.monotonic()
            if time.monotonic() > deadline:
                meta["truncated"] = True
                meta["error"] = "step time limit"
                break
    except ProviderError as exc:
        meta["truncated"], meta["error"] = True, str(exc)
    except (OSError, ValueError) as exc:  # socket timeouts and broken streams part way through
        meta["truncated"], meta["error"] = True, f"{type(exc).__name__}: {exc}"
    return "".join(parts), meta


def complete(messages, *, max_tokens=None, continuations=None, step_seconds=None):
    """Return the full answer for ``messages``, continuing cut-off output and falling back across models."""
    from . import accounts, ai_budget
    accounts.require_plan(ai_budget.current_tenant())
    plan = candidates()
    continuations = int(_float("AADHI_FACTORY_CONTINUATIONS", "4")) if continuations is None else continuations
    step_seconds = step_seconds or _float("AADHI_FACTORY_STEP_SECONDS", "2400")
    deadline = time.monotonic() + step_seconds
    current = _step.get()
    text = current.resume_text() if current else ""
    errors = []
    rounds = 0
    index = 0
    while index < len(plan) and time.monotonic() < deadline:
        candidate = plan[index]
        budget = max_tokens or step_tokens(candidate[0])
        call = messages if not text else list(messages) + [{"role": "assistant", "content": text}, {"role": "user", "content": CONTINUE}]
        keep = [(lambda partial, before=text: current.keep(_join(before, partial))), time.monotonic()] if current else None
        chunk, meta = _stream_once(candidate, call, budget, deadline, keep)
        if meta.get("error"):
            _log.warning("App Builder model %s/%s: %s", candidate[0], candidate[1], meta["error"])
        if not chunk.strip():
            errors.append(f"{candidate[0]}/{candidate[1]}: {meta.get('error') or 'empty response'}")
            index += 1  # nothing written: try the next model
            continue
        text = _join(text, chunk)
        if not meta.get("truncated"):
            if current:
                current.clear()  # the caller now owns the full answer; a retry starts fresh
            return text
        if current:
            current.keep(text)
        rounds += 1
        if rounds > continuations:
            break
    raise GenerationError("The model did not finish this step: " + ("; ".join(errors) or "output was cut off")[:600])


def _join(text, chunk):
    """Append a continuation, dropping a repeated overlap the model sometimes re-sends."""
    if not text:
        return chunk
    for size in range(min(200, len(chunk), len(text)), 20, -1):
        if text.endswith(chunk[:size]):
            return text + chunk[size:]
    return text + chunk
