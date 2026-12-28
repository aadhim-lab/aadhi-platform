"""Model provider adapters for the Aadhi AI layer.

Each adapter streams plain text deltas from one provider:

* ``claude``   Anthropic Messages API through the official ``anthropic`` SDK.
* ``openai``   OpenAI Responses API (``/v1/responses``) over HTTPS.
* ``deepseek`` DeepSeek's OpenAI-format Chat Completions API.
* ``ollama_cloud`` Open models (DeepSeek, Gemma, GLM, Kimi, Nemotron...) on Ollama Cloud,
                 same ``/api/chat`` format as local Ollama, with an API key.
* ``local``    The private Ollama server (``/api/chat``), kept warm with ``keep_alive``.

Endpoints and keys come only from server configuration, never from customers.
"""
import json
import os
import threading
from contextlib import contextmanager
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

from . import ai_budget


class ProviderError(Exception):
    """A provider call failed. ``retryable`` tells the router to try another model."""

    def __init__(self, message, *, status=None, retryable=True):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


PROVIDER_LABELS = {"claude": "Claude", "openai": "OpenAI", "deepseek": "DeepSeek", "ollama_cloud": "Open models (Ollama Cloud)",
                   "local": "Aadhi Local"}


def _env(name, default=""):
    return (os.environ.get(name) or default).strip()


def provider_config(name):
    """Return the server configuration for a provider, or None when it is not configured."""
    if name == "claude":
        key = _env("AADHI_ANTHROPIC_API_KEY") or _env("ANTHROPIC_API_KEY")
        return {"name": name, "key": key, "base": _env("AADHI_ANTHROPIC_BASE_URL") or None} if key else None
    if name == "openai":
        key = _env("AADHI_OPENAI_API_KEY")
        return {"name": name, "key": key, "base": _env("AADHI_OPENAI_BASE_URL", "https://api.openai.com/v1")} if key else None
    if name == "deepseek":
        key = _env("AADHI_DEEPSEEK_API_KEY")
        return {"name": name, "key": key, "base": _env("AADHI_DEEPSEEK_BASE_URL", "https://api.deepseek.com")} if key else None
    if name == "ollama_cloud":
        key = _env("AADHI_OLLAMA_API_KEY")
        return {"name": name, "key": key, "base": _env("AADHI_OLLAMA_CLOUD_BASE_URL", "https://ollama.com")} if key else None
    if name == "local":
        if _env("AADHI_LOCAL_MODEL_DISABLED") == "1":
            return None
        if _env("AADHI_AI_PROVIDER", "ollama") != "ollama":
            return None
        base = _env("AADHI_AI_BASE_URL", "http://127.0.0.1:11434")
        extra = [b.strip() for b in _env("AADHI_AI_EXTRA_BASE_URLS").split(",") if b.strip()]
        return {"name": name, "base": base, "pool": list(dict.fromkeys([base] + extra))[:8]}
    return None


def _check_endpoint(base, *, https_only):
    url = urlsplit(base)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ProviderError("Invalid configured model endpoint", retryable=False)
    if https_only and url.scheme != "https":
        raise ProviderError("External provider requires HTTPS", retryable=False)
    return base.rstrip("/")


def _post(url, payload, headers, timeout):
    request = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        return build_opener(_NoRedirect()).open(request, timeout=timeout)
    except HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(600).decode("utf-8", "replace")
        except Exception:
            pass
        retryable = exc.code in (408, 409, 425, 429) or exc.code >= 500
        raise ProviderError(f"HTTP {exc.code}: {detail[:300]}", status=exc.code, retryable=retryable) from None
    except (URLError, TimeoutError, OSError) as exc:
        raise ProviderError(f"Connection failed: {exc}") from None


def _sse_lines(response):
    """Yield the data payload of each server-sent event line."""
    for raw in response:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("data:"):
            data = line[5:].strip()
            if data and data != "[DONE]":
                yield data


def _split_system(messages):
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    rest = [m for m in messages if m["role"] in ("user", "assistant")]
    # Providers want the conversation to start with the user and alternate roles.
    merged = []
    for m in rest:
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1] = {**merged[-1], "content": merged[-1]["content"] + "\n\n" + m["content"]}
        else:
            merged.append(dict(m))
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    if not merged:
        raise ProviderError("Conversation has no user message", retryable=False)
    return system, merged


# ---------------------------------------------------------------- Claude ----

_FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")


def _claude_stream(cfg, model, messages, *, images, max_tokens, effort, timeout, meta=None):
    try:
        import anthropic
    except ImportError:
        raise ProviderError("The anthropic package is not installed", retryable=False) from None
    system, convo = _split_system(messages)
    if images:
        last = convo[-1]
        convo[-1] = {"role": "user", "content": [
            *({"type": "image", "source": {"type": "base64", "media_type": i["media_type"], "data": i["data"]}} for i in images),
            {"type": "text", "text": last["content"]},
        ]}
    client = anthropic.Anthropic(api_key=cfg["key"], base_url=cfg.get("base"), timeout=timeout, max_retries=1)
    params = {"model": model, "max_tokens": max_tokens, "messages": convo}
    if system:
        params["system"] = system
    if effort:
        params["output_config"] = {"effort": effort}
    try:
        if model in _FALLBACK_MODELS:
            # Server-side refusal fallback keeps answers flowing when a safety classifier declines.
            stream_cm = client.beta.messages.stream(**params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        else:
            stream_cm = client.messages.stream(**params)
        with stream_cm as stream:
            for text in stream.text_stream:
                yield text
            final = stream.get_final_message()
            if meta is not None:
                meta["truncated"] = final.stop_reason == "max_tokens"
            if final.stop_reason == "refusal":
                yield "\n\n_The model declined this request._"
    except anthropic.RateLimitError as exc:
        raise ProviderError(f"Claude rate limited: {exc}", status=429) from None
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise ProviderError(f"Claude rejected the API key: {exc}", status=401, retryable=True) from None
    except anthropic.NotFoundError as exc:
        raise ProviderError(f"Claude model not found: {exc}", status=404, retryable=True) from None
    except anthropic.BadRequestError as exc:
        raise ProviderError(f"Claude bad request: {exc}", status=400, retryable=True) from None
    except anthropic.APIStatusError as exc:
        raise ProviderError(f"Claude error {exc.status_code}", status=exc.status_code) from None
    except anthropic.APIConnectionError as exc:
        raise ProviderError(f"Claude connection failed: {exc}") from None


# ---------------------------------------------------------------- OpenAI ----

def _openai_stream(cfg, model, messages, *, images, max_tokens, effort, timeout, meta=None):
    base = _check_endpoint(cfg["base"], https_only=True)
    system, convo = _split_system(messages)
    items = []
    for index, m in enumerate(convo):
        if m["role"] == "user":
            parts = [{"type": "input_text", "text": m["content"]}]
            if images and index == len(convo) - 1:
                parts = [{"type": "input_image", "image_url": f"data:{i['media_type']};base64,{i['data']}"} for i in images] + parts
            items.append({"role": "user", "content": parts})
        else:
            items.append({"role": "assistant", "content": [{"type": "output_text", "text": m["content"]}]})
    payload = {"model": model, "input": items, "stream": True, "max_output_tokens": max_tokens}
    if system:
        payload["instructions"] = system
    if effort:
        payload["reasoning"] = {"effort": {"max": "high", "xhigh": "high"}.get(effort, effort)}
    with _post(base + "/responses", payload, {"Authorization": "Bearer " + cfg["key"]}, timeout) as response:
        for data in _sse_lines(response):
            try:
                event = json.loads(data)
            except ValueError:
                continue
            kind = event.get("type")
            if kind == "response.output_text.delta" and isinstance(event.get("delta"), str):
                yield event["delta"]
            elif kind == "response.incomplete" and meta is not None:
                meta["truncated"] = ((event.get("response") or {}).get("incomplete_details") or {}).get("reason") == "max_output_tokens"
            elif kind in ("response.failed", "error"):
                message = (event.get("response") or {}).get("error") or event.get("error") or event
                raise ProviderError(f"OpenAI stream error: {json.dumps(message)[:300]}")


# ------------------------------------------------- DeepSeek (chat format) ----

def _chat_completions_stream(cfg, model, messages, *, images, max_tokens, effort, timeout, meta=None):
    base = _check_endpoint(cfg["base"], https_only=True)
    system, convo = _split_system(messages)
    payload = {"model": model, "stream": True, "max_tokens": max_tokens,
               "messages": ([{"role": "system", "content": system}] if system else []) + convo}
    with _post(base + "/chat/completions", payload, {"Authorization": "Bearer " + cfg["key"]}, timeout) as response:
        for data in _sse_lines(response):
            try:
                event = json.loads(data)
            except ValueError:
                continue
            choice = (event.get("choices") or [{}])[0]
            delta = choice.get("delta") or {}
            if isinstance(delta.get("content"), str) and delta["content"]:
                yield delta["content"]
            if meta is not None and choice.get("finish_reason"):
                meta["truncated"] = choice["finish_reason"] == "length"


# ------------------------------------------------------------- Ollama -------

def ollama_keep_alive():
    """How long Ollama keeps the model loaded. Default: always, so idle chats never reload the model."""
    raw = _env("AADHI_OLLAMA_KEEP_ALIVE", "-1")
    try:
        return int(raw)
    except ValueError:
        return raw


def local_options():
    """Ollama options every request to the Aadhi-hosted model shares.

    Ollama reloads a model whenever ``num_ctx`` changes between requests, which takes a minute or
    more on CPU. Chat, agents and App Builder therefore all send the same context size.
    """
    raw = _env("AADHI_OLLAMA_NUM_CTX")
    try:
        return {"num_ctx": max(2048, min(int(raw), 131072))} if raw else {}
    except ValueError:
        return {}


# Several Aadhi-hosted Ollama servers (AADHI_AI_BASE_URL plus AADHI_AI_EXTRA_BASE_URLS) share the load:
# each request goes to the server with the fewest requests in flight, and moves to the next server
# when one cannot be reached. A CPU server answers one request at a time, so each server added
# roughly doubles how many people the local model can serve at once.
_busy_lock = threading.Lock()
_busy = {}


def _affinity(payload):
    """A stable key for a conversation: its system prompt, sources and first question.

    Ollama caches the prompt it read last; sending the next turn of the same conversation (or the
    same page) to the same server skips re-reading it, which costs ~40 s per 2,000 tokens on CPU.
    """
    import hashlib
    messages = payload.get("messages") or []
    head = [m.get("content") for m in messages if m.get("role") == "system"]
    first_user = next((m.get("content") for m in messages if m.get("role") == "user"), "")
    return hashlib.sha256(json.dumps([head, first_user], default=str).encode()).digest()


def model_servers():
    """Specialist models on their own servers: AADHI_LOCAL_MODEL_SERVERS="qwen3-coder:30b=http://h1:11434|http://h2:11434;gpt-oss:20b=http://h3:11434".

    A model listed here is only sent to its servers (so a large model never evicts the chat model from
    the shared pool); every other model uses the shared pool.
    """
    out = {}
    for entry in _env("AADHI_LOCAL_MODEL_SERVERS").split(";"):
        model, _, urls = entry.partition("=")
        bases = [u.strip() for u in urls.split("|") if u.strip()]
        if model.strip() and bases:
            out[model.strip()] = bases[:8]
    return out


def servers_for(cfg, model):
    return model_servers().get(model or "") or cfg.get("pool") or [cfg["base"]]


def _pool(cfg, payload=None):
    """Servers in order: fewest requests in flight first; among equally busy servers, the one this
    conversation went to before (by a stable hash), so its prompt is still cached there."""
    bases = servers_for(cfg, (payload or {}).get("model"))
    preferred = bases[_affinity(payload)[0] % len(bases)] if payload and len(bases) > 1 else bases[0]
    with _busy_lock:
        return sorted(bases, key=lambda b: (_busy.get(b, 0), b != preferred))


@contextmanager
def _local_open(cfg, path, payload, timeout):
    """POST to the least busy local Ollama server, failing over on connection errors."""
    errors = []
    for base in _pool(cfg, payload):
        url = _check_endpoint(base, https_only=False) + path
        try:
            response = _post(url, payload, {}, timeout)
        except ProviderError as exc:
            if exc.status is None:  # unreachable: try the next server
                errors.append(f"{base}: {exc}")
                continue
            raise
        with _busy_lock:
            _busy[base] = _busy.get(base, 0) + 1
        try:
            with response:
                yield response
        finally:
            with _busy_lock:
                _busy[base] -= 1
        return
    raise ProviderError("No local model server reachable: " + " | ".join(errors)[:600])


def local_pool_status():
    cfg = provider_config("local")
    if not cfg:
        return []
    with _busy_lock:
        bases = list(dict.fromkeys((cfg.get("pool") or [cfg["base"]]) + [b for v in model_servers().values() for b in v]))
        return [{"server": i, "in_flight": _busy.get(b, 0)} for i, b in enumerate(bases)]


def warm_local(model, *, timeout=300, prime=None):
    """Keep ``model`` loaded on every private Ollama server (keeps the first chat fast).

    With ``prime`` (a message list), each server also reads that prompt and generates one token, so
    the shared start of every chat (Aadhi's system prompt) sits in Ollama's prompt cache and the
    first answer after a quiet period does not re-read it on CPU. Returns the servers that failed.
    """
    cfg = provider_config("local")
    if not cfg:
        return []
    payload = {"model": model, "messages": prime or [], "keep_alive": ollama_keep_alive(), "stream": False,
               "options": {**local_options(), **({"num_predict": 1} if prime else {})}}
    if prime:
        payload["think"] = False
    failed = []
    for base in servers_for(cfg, model):
        try:
            with _post(_check_endpoint(base, https_only=False) + "/api/chat", payload, {}, timeout) as response:
                response.read(100_000)
        except ProviderError as exc:
            failed.append(f"{base}: {exc}")
    return failed


def _set_think(payload, model):
    """Thinking off by default for speed. gpt-oss cannot turn it off, only down, so it gets "low"."""
    think = _env("AADHI_OLLAMA_THINK", "false")
    if think not in ("true", "false"):
        return
    if (model or "").startswith("gpt-oss"):
        payload["think"] = "high" if think == "true" else "low"
    else:
        payload["think"] = think == "true"


def _local_stream(cfg, model, messages, *, images, max_tokens, effort, timeout, meta=None, options=None):
    """Ollama ``/api/chat``: the private server (``local``) or Ollama Cloud (``ollama_cloud``, HTTPS + key)."""
    cloud = cfg.get("name") == "ollama_cloud"
    system, convo = _split_system(messages)
    if images:
        convo[-1] = {**convo[-1], "images": [i["data"] for i in images]}
    payload = {"model": model, "stream": True,
               "messages": ([{"role": "system", "content": system}] if system else []) + convo,
               "options": {"num_predict": max_tokens, **({} if cloud else local_options()), **(options or {})}}
    if not cloud:
        # Cloud models are always loaded and choose their own thinking behaviour.
        payload["keep_alive"] = ollama_keep_alive()
        _set_think(payload, model)
    if cloud:
        opened = _post(_check_endpoint(cfg["base"], https_only=True) + "/api/chat", payload, {"Authorization": "Bearer " + cfg["key"]}, timeout)
    else:
        opened = _local_open(cfg, "/api/chat", payload, timeout)
    with opened as response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("error"):
                raise ProviderError(f"Ollama error: {str(event['error'])[:300]}")
            text = (event.get("message") or {}).get("content")
            if text:
                yield text
            if event.get("done"):
                if meta is not None:
                    meta["truncated"] = event.get("done_reason") == "length"
                break


_ADAPTERS = {"claude": _claude_stream, "openai": _openai_stream, "deepseek": _chat_completions_stream,
             "ollama_cloud": _local_stream, "local": _local_stream}


def _chars(messages):
    total = 0
    for m in messages or []:
        content = m.get("content") if isinstance(m, dict) else None
        if isinstance(content, str):
            total += len(content)
        elif isinstance(content, list):
            total += sum(len(json.dumps(part, default=str)) for part in content)
        if isinstance(m, dict) and m.get("tool_calls"):
            total += len(json.dumps(m["tool_calls"], default=str))
    return total


def _check_budget(provider, tenant):
    reason = ai_budget.blocked(provider, tenant)
    if reason:
        raise ProviderError(reason[:1].upper() + reason[1:], retryable=True)


def stream(provider, model, messages, *, images=None, max_tokens=8000, effort=None, timeout=60, meta=None, cfg=None, options=None, tenant=None):
    """Yield text deltas from ``provider``. Raises ProviderError on failure.

    ``meta`` (a dict) receives ``truncated=True`` when the model stopped at the token limit.
    ``cfg`` overrides the server configuration (operator-defined routes); ``options`` are extra Ollama options.
    Paid providers are checked against their spending caps first and every call is added to the
    ledger (ai_budget); ``tenant`` is the organization paying, by default the one in ai_plans' scope.
    """
    cfg = cfg or provider_config(provider)
    if not cfg:
        raise ProviderError(f"{provider} is not configured", retryable=True)
    extra = {"meta": meta}
    if provider == "local" and options:
        extra["options"] = options
    adapter = _ADAPTERS[provider](cfg, model, messages, images=images or [], max_tokens=max_tokens, effort=effort, timeout=timeout, **extra)
    if provider not in ai_budget.PAID:
        yield from adapter
        return
    _check_budget(provider, tenant)
    out = 0
    try:
        for text in adapter:
            out += len(text)
            yield text
    finally:
        if out:
            ai_budget.record(provider, model, ai_budget.tokens(_chars(messages)) + 1000 * len(images or []), ai_budget.tokens(out), tenant)


# ------------------------------------------- OpenAI-format tool calling ----

def _chat_completions_url(provider, cfg):
    """Each provider's OpenAI-compatible /chat/completions endpoint (used for tool calling)."""
    if provider == "claude":
        return _check_endpoint(cfg.get("base") or "https://api.anthropic.com", https_only=True) + "/v1/chat/completions"
    if provider in ("openai", "deepseek"):
        return _check_endpoint(cfg["base"], https_only=True) + "/chat/completions"
    if provider == "ollama_cloud":
        return _check_endpoint(cfg["base"], https_only=True) + "/v1/chat/completions"
    return _check_endpoint(cfg["base"], https_only=False) + "/v1/chat/completions"


def chat_completion(provider, model, body, *, timeout=60, tenant=None):
    """One non-streaming OpenAI-format chat completion (messages, tools, tool_choice...) on ``provider``.

    Returns the provider's JSON response. Raises ProviderError on failure. Paid calls are capped
    and recorded like ``stream``.
    """
    cfg = provider_config(provider)
    if not cfg:
        raise ProviderError(f"{provider} is not configured", retryable=True)
    if provider == "local":
        return _local_chat_completion(cfg, model, body, timeout)
    _check_budget(provider, tenant)
    result = _remote_chat_completion(provider, cfg, model, body, timeout)
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    message = result["choices"][0]["message"]
    prompt = usage.get("prompt_tokens") or ai_budget.tokens(_chars(body.get("messages")) + len(json.dumps(body.get("tools") or [])))
    completion = usage.get("completion_tokens") or ai_budget.tokens(len(message.get("content") or "") + len(json.dumps(message.get("tool_calls") or [])))
    details = usage.get("prompt_tokens_details") if isinstance(usage.get("prompt_tokens_details"), dict) else {}
    repeated = usage.get("prompt_cache_hit_tokens") or details.get("cached_tokens") or 0
    ai_budget.record(provider, model, int(prompt), int(completion), tenant, int(repeated))
    return result


def _remote_chat_completion(provider, cfg, model, body, timeout):
    payload = {**body, "model": model, "stream": False}
    if provider == "openai" and "max_tokens" in payload:
        payload["max_completion_tokens"] = payload.pop("max_tokens")
    headers = {"Authorization": "Bearer " + cfg["key"]} if cfg.get("key") else {}
    with _post(_chat_completions_url(provider, cfg), payload, headers, timeout) as response:
        raw = response.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ProviderError("Model response too large", retryable=False)
    try:
        result = json.loads(raw)
        message = result["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise ProviderError("Invalid model response") from None
    if not isinstance(message, dict) or not (message.get("content") or message.get("tool_calls")):
        raise ProviderError("Empty model response")
    return result


def _local_chat_completion(cfg, model, body, timeout):
    """Tool calling on the private Ollama server through its native /api/chat, so the request shares
    the context size and keep-alive of every other local request (no model reload)."""
    messages = []
    for m in body.get("messages") or []:
        m = dict(m)
        if isinstance(m.get("content"), list):
            m["content"] = "\n".join(p.get("text", "") for p in m["content"] if isinstance(p, dict))
        if m.get("content") is None:
            m["content"] = ""
        if m.get("tool_calls"):
            calls = []
            for call in m["tool_calls"]:
                fn = dict(call.get("function") or {})
                if isinstance(fn.get("arguments"), str):
                    try:
                        fn["arguments"] = json.loads(fn["arguments"] or "{}")
                    except ValueError:
                        fn["arguments"] = {}
                calls.append({"function": fn})
            m["tool_calls"] = calls
        messages.append(m)
    options = {**local_options()}
    if body.get("max_tokens"):
        options["num_predict"] = body["max_tokens"]
    for key in ("temperature", "top_p", "seed", "stop"):
        if key in body:
            options[key] = body[key]
    payload = {"model": model, "messages": messages, "stream": False, "keep_alive": ollama_keep_alive(), "options": options}
    if body.get("tools"):
        payload["tools"] = body["tools"]
    _set_think(payload, model)
    with _local_open(cfg, "/api/chat", payload, timeout) as response:
        raw = response.read(4_000_001)
    try:
        result = json.loads(raw)
        message = result["message"]
    except (ValueError, KeyError, TypeError):
        raise ProviderError("Invalid model response") from None
    if result.get("error"):
        raise ProviderError(f"Ollama error: {str(result['error'])[:300]}")
    out = {"role": "assistant", "content": message.get("content") or None}
    calls = []
    for index, call in enumerate(message.get("tool_calls") or []):
        fn = call.get("function") or {}
        args = fn.get("arguments")
        calls.append({"id": call.get("id") or f"call_{index}_{abs(hash(json.dumps(fn, sort_keys=True, default=str))) % 10**8}",
                      "type": "function",
                      "function": {"name": fn.get("name", ""), "arguments": args if isinstance(args, str) else json.dumps(args or {})}})
    if calls:
        out["tool_calls"] = calls
    if not (out["content"] or calls):
        raise ProviderError("Empty model response")
    prompt, completion = result.get("prompt_eval_count", 0), result.get("eval_count", 0)
    return {"choices": [{"message": out, "finish_reason": "tool_calls" if calls else ("length" if result.get("done_reason") == "length" else "stop")}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}}
