"""Aadhi Universe as an OpenAI-compatible chat API.

Outside tools that accept "an OpenAI-compatible endpoint" (n8n, Onyx, marimo, Open WebUI,
Goose, OpenCode, Hermes Agent, OpenClaw and similar) can use Aadhi Universe as their model:

    base URL  https://<aadhi host>/api/openai/v1
    API key   an Aadhi access token (the same personal tokens used for MCP)
    model     aadhi-universe   (or auto, claude, openai, deepseek, ollama_cloud, local, provider:model)

Requests run through the same router, organization policy (cloud on/off, plan), daily quota
and concurrency slots as the in-app assistant. Tool/function calling is not offered yet:
requests that send ``tools`` get a clear 400 so agents fail loudly instead of silently.
"""
import json
import time
import uuid

from . import ai_router, assistant

MODEL_ALIASES = {ai_router.UNIVERSE_MODEL: "aadhi", "aadhi": "aadhi", "aadhi-llm": "aadhi", "auto": "auto"}
MAX_MESSAGES = 200
MAX_CHARS = 200_000
MAX_OUTPUT_TOKENS = 16000


class CompatError(Exception):
    """A request error reported in OpenAI's error format."""

    def __init__(self, status, message, code="invalid_request_error"):
        super().__init__(message)
        self.status = status
        self.code = code


def error_body(message, code="invalid_request_error"):
    return {"error": {"message": message, "type": code, "param": None, "code": None}}


def list_models(tenant):
    """Models this organization may use, in OpenAI's /models format."""
    status = assistant.status(tenant)
    ids = [ai_router.UNIVERSE_MODEL] + [m["id"] for m in status["modes"] if m["id"] != "aadhi"]
    created = int(time.time())
    return {"object": "list", "data": [{"id": i, "object": "model", "created": created, "owned_by": "aadhi"} for i in ids]}


def _mode_for(model):
    if not isinstance(model, str) or not model or len(model) > 200:
        raise CompatError(400, "model is required, for example \"aadhi-universe\"")
    if model in MODEL_ALIASES:
        return MODEL_ALIASES[model]
    if model in ai_router.PROVIDERS or (":" in model and model.split(":", 1)[0] in ai_router.PROVIDERS):
        return model
    raise CompatError(404, f"The model '{model[:80]}' does not exist. Use aadhi-universe or GET /models.", "model_not_found")


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if not isinstance(part, dict) or part.get("type") not in ("text", "input_text"):
                raise CompatError(400, "Only text message content is supported on this endpoint")
            if not isinstance(part.get("text"), str):
                raise CompatError(400, "Invalid text content")
            parts.append(part["text"])
        return "\n".join(parts)
    if content is None:
        return ""
    raise CompatError(400, "Invalid message content")


def _messages(raw):
    if not isinstance(raw, list) or not raw or len(raw) > MAX_MESSAGES:
        raise CompatError(400, f"messages must be a list of 1 to {MAX_MESSAGES} messages")
    out, total = [], 0
    for m in raw:
        if not isinstance(m, dict):
            raise CompatError(400, "Invalid message")
        role = {"developer": "system"}.get(m.get("role"), m.get("role"))
        if role in ("tool", "function") or m.get("tool_calls"):
            raise CompatError(400, "Tool calling is not supported on Aadhi Universe yet. Connect Aadhi tools over MCP instead.")
        if role not in ("system", "user", "assistant"):
            raise CompatError(400, "Message role must be system, user or assistant")
        text = _text(m.get("content"))
        total += len(text)
        if total > MAX_CHARS:
            raise CompatError(400, "The conversation is too long for this endpoint")
        if text.strip():
            out.append({"role": role, "content": text})
    if not any(m["role"] == "user" for m in out):
        raise CompatError(400, "messages must include a user message")
    return out


def prepare(ctx, body):
    """Validate a /chat/completions body and reserve capacity. Returns a request dict for events()."""
    if not isinstance(body, dict):
        raise CompatError(400, "Request body must be a JSON object")
    if body.get("tools") or body.get("functions"):
        raise CompatError(400, "Tool calling is not supported on Aadhi Universe yet. Use it for chat, or connect Aadhi tools over MCP.")
    if body.get("n") not in (None, 1):
        raise CompatError(400, "Only n=1 is supported")
    requested = body.get("max_completion_tokens", body.get("max_tokens"))
    if requested is not None and (type(requested) is not int or requested < 1):
        raise CompatError(400, "max_tokens must be a positive integer")
    max_tokens = min(requested or 8000, MAX_OUTPUT_TOKENS)
    model = body.get("model")
    mode = _mode_for(model)
    messages = _messages(body.get("messages"))
    uid, tenant = ctx["uid"], ctx["tenant"]
    assistant.authorize(uid, tenant)
    if not assistant.enabled():
        raise RuntimeError("Assistant disabled")
    mode, allow_cloud = ai_router.resolve_mode(tenant, mode)
    prompt = next(m["content"] for m in reversed(messages) if m["role"] == "user")
    task = ai_router.classify(prompt)
    ai_router.candidates(mode, task, allow_cloud=allow_cloud)  # rejects unavailable providers before any work
    assistant._acquire()
    try:
        assistant.reserve_usage(uid, tenant)
    except BaseException:
        assistant._slots.release()
        raise
    return {"model": model, "mode": mode, "allow_cloud": allow_cloud, "messages": messages, "task": task,
            "max_tokens": max_tokens, "id": "chatcmpl-" + uuid.uuid4().hex, "created": int(time.time()), "ctx": ctx}


def events(request):
    """Router events for a prepared request. Releases the slot when done."""
    try:
        yield from ai_router.stream(request["messages"], mode=request["mode"], task=request["task"],
                                    max_tokens=request["max_tokens"], allow_cloud=request["allow_cloud"])
        assistant.authorize(request["ctx"]["uid"], request["ctx"]["tenant"])
    finally:
        assistant._slots.release()


def _route_fields(route):
    return {"aadhi_route": {k: route[k] for k in ("provider", "model", "task", "fallbacks", "blend") if k in route}}


def complete(request):
    """Non-streaming response in OpenAI's chat.completion format."""
    parts, route = [], {}
    for event in events(request):
        if event["type"] == "text":
            parts.append(event["text"])
        elif event["type"] in ("route", "done"):
            route.update({k: v for k, v in event.items() if k != "type"})
    text = "".join(parts)
    return {"id": request["id"], "object": "chat.completion", "created": request["created"], "model": request["model"],
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                         "finish_reason": "length" if route.get("partial") else "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            **_route_fields(route)}


def sse(request, on_error):
    """Streaming response: OpenAI chat.completion.chunk events, then [DONE]."""
    def chunk(delta, finish=None, extra=None):
        body = {"id": request["id"], "object": "chat.completion.chunk", "created": request["created"], "model": request["model"],
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}], **(extra or {})}
        return "data: " + json.dumps(body, ensure_ascii=False) + "\n\n"

    started = False
    route = {}
    try:
        for event in events(request):
            if event["type"] in ("route", "done"):
                route.update({k: v for k, v in event.items() if k != "type"})
            if event["type"] == "text":
                if not started:
                    started = True
                    yield chunk({"role": "assistant", "content": ""})
                yield chunk({"content": event["text"]})
        if not started:
            yield chunk({"role": "assistant", "content": ""})
        yield chunk({}, "length" if route.get("partial") else "stop", _route_fields(route))
    except Exception as exc:
        status, message = on_error(exc)
        yield "data: " + json.dumps(error_body(message, "server_error" if status >= 500 else "invalid_request_error")) + "\n\n"
    yield "data: [DONE]\n\n"
