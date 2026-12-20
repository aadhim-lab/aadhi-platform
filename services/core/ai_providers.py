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
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError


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
        return {"name": name, "base": _env("AADHI_AI_BASE_URL", "http://127.0.0.1:11434")}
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


def local_num_ctx():
    """The context window every private-Ollama request asks for. Ollama reloads the model whenever
    ``num_ctx`` differs from the loaded one, so chat, the gateway and the factory must all send the same."""
    raw = _env("AADHI_OLLAMA_NUM_CTX")
    if not raw:
        return None
    try:
        return max(2048, min(int(raw), 131072))
    except ValueError:
        return None


def warm_local(timeout=600):
    """Load the private model now (an empty /api/generate loads it), so the first question is not a cold start."""
    cfg = provider_config("local")
    if not cfg:
        return False
    payload = {"model": _env("AADHI_AI_MODEL", "qwen3:8b"), "keep_alive": ollama_keep_alive()}
    if local_num_ctx():
        payload["options"] = {"num_ctx": local_num_ctx()}
    with _post(_check_endpoint(cfg["base"], https_only=False) + "/api/generate", payload, {}, timeout) as response:
        response.read()
    return True


def start_keep_warm():
    """Background thread: warm the private model at start-up and every AADHI_OLLAMA_WARM_SECONDS
    (unset or 0: off; production sets 240). Reloads it after an Ollama restart before a user has to wait."""
    import threading
    import time
    try:
        interval = float(_env("AADHI_OLLAMA_WARM_SECONDS", "0"))
    except ValueError:
        interval = 0.0
    if interval <= 0 or not provider_config("local"):
        return None

    def loop():
        while True:
            try:
                warm_local()
            except Exception:  # noqa: BLE001 - a failed ping must never stop the app
                pass
            time.sleep(max(30.0, interval))

    thread = threading.Thread(target=loop, name="ollama-keep-warm", daemon=True)
    thread.start()
    return thread


def _local_stream(cfg, model, messages, *, images, max_tokens, effort, timeout, meta=None, options=None):
    """Ollama ``/api/chat``: the private server (``local``) or Ollama Cloud (``ollama_cloud``, HTTPS + key)."""
    cloud = cfg.get("name") == "ollama_cloud"
    base = _check_endpoint(cfg["base"], https_only=cloud)
    system, convo = _split_system(messages)
    if images:
        convo[-1] = {**convo[-1], "images": [i["data"] for i in images]}
    payload = {"model": model, "stream": True,
               "messages": ([{"role": "system", "content": system}] if system else []) + convo,
               "options": {"num_predict": max_tokens, **(options or {})}}
    if not cloud:
        # Cloud models are always loaded and choose their own thinking behaviour.
        payload["keep_alive"] = ollama_keep_alive()
        if local_num_ctx() and "num_ctx" not in payload["options"]:
            payload["options"]["num_ctx"] = local_num_ctx()
        think = _env("AADHI_OLLAMA_THINK", "false")
        if think in ("true", "false"):
            payload["think"] = think == "true"
    headers = {"Authorization": "Bearer " + cfg["key"]} if cloud else {}
    with _post(base + "/api/chat", payload, headers, timeout) as response:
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


def stream(provider, model, messages, *, images=None, max_tokens=8000, effort=None, timeout=60, meta=None, cfg=None, options=None):
    """Yield text deltas from ``provider``. Raises ProviderError on failure.

    ``meta`` (a dict) receives ``truncated=True`` when the model stopped at the token limit.
    ``cfg`` overrides the server configuration (operator-defined routes); ``options`` are extra Ollama options.
    """
    cfg = cfg or provider_config(provider)
    if not cfg:
        raise ProviderError(f"{provider} is not configured", retryable=True)
    extra = {"meta": meta}
    if provider == "local" and options:
        extra["options"] = options
    yield from _ADAPTERS[provider](cfg, model, messages, images=images or [], max_tokens=max_tokens, effort=effort, timeout=timeout, **extra)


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


def chat_completion(provider, model, body, *, timeout=60):
    """One non-streaming OpenAI-format chat completion (messages, tools, tool_choice...) on ``provider``.

    Returns the provider's JSON response. Raises ProviderError on failure.
    """
    cfg = provider_config(provider)
    if not cfg:
        raise ProviderError(f"{provider} is not configured", retryable=True)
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
