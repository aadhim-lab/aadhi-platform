"""Aadhi Universe as an OpenAI-compatible chat API.

Outside tools that accept "an OpenAI-compatible endpoint" (n8n, Onyx, marimo, Open WebUI,
Goose, OpenCode, Hermes Agent, OpenClaw and similar) can use Aadhi Universe as their model:

    base URL  https://<aadhi host>/api/openai/v1
    API key   an Aadhi access token (the same personal tokens used for MCP)
    model     aadhi-universe   (or auto, claude, openai, deepseek, ollama_cloud, local, provider:model)

Requests run through the same router, organization policy (cloud on/off, plan), daily quota
and concurrency slots as the in-app assistant.

Requests with ``tools`` (agents such as Hermes Agent, Goose, OpenCode, n8n AI Agent) go to
the same ordered model plan, but through each provider's own OpenAI-compatible
``/chat/completions`` endpoint, so tool calls and tool results pass through unchanged.
"""
import json
import os
import queue
import re
import threading
import time
import uuid

from . import ai_budget, ai_providers, ai_router, assistant
from .ai_providers import ProviderError

MODEL_ALIASES = {ai_router.UNIVERSE_MODEL: "aadhi", "aadhi": "aadhi", "aadhi-llm": "aadhi", "auto": "auto"}
MAX_MESSAGES = 200
MAX_CHARS = 200_000
MAX_OUTPUT_TOKENS = 16000
MAX_TOOL_BODY = 1_000_000
MAX_TOOLS = 128
TOOL_FIELDS = ("tools", "tool_choice", "parallel_tool_calls", "temperature", "top_p", "stop", "response_format", "seed")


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
            raise CompatError(400, "Tool messages need the tools list in the same request")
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


def _tool_messages(raw):
    """Agent conversations: pass messages through (tool calls and results included) after basic checks."""
    if not isinstance(raw, list) or not raw or len(raw) > MAX_MESSAGES * 2:
        raise CompatError(400, "messages must be a non-empty list")
    if len(json.dumps(raw)) > MAX_TOOL_BODY:
        raise CompatError(400, "The conversation is too long for this endpoint")
    out = []
    for m in raw:
        if not isinstance(m, dict) or m.get("role") not in ("system", "developer", "user", "assistant", "tool"):
            raise CompatError(400, "Message role must be system, developer, user, assistant or tool")
        m = {k: v for k, v in m.items() if k in ("role", "content", "name", "tool_calls", "tool_call_id")}
        if m["role"] == "developer":
            m["role"] = "system"
        out.append(m)
    if not any(m["role"] == "user" for m in out):
        raise CompatError(400, "messages must include a user message")
    return out


# A helper of Aadhi sends its whole conversation again with every step. After this many steps it has to answer.
# The same goes for this many answers from its tools: it can ask for several in one step.
HELPER_STEPS, HELPER_LOOKUPS = 25, 40
# About 45,000 tokens. A helper works with 65,536, and without room for the answer it breaks off in the middle.
HELPER_CHARS = 140_000
ANSWER_NOW = "You have used all the steps for this task. Write the best final answer now from what you found, and say what is missing."


def prepare(ctx, body):
    """Validate a /chat/completions body and reserve capacity. Returns a request dict for events()."""
    if not isinstance(body, dict):
        raise CompatError(400, "Request body must be a JSON object")
    if body.get("functions"):
        raise CompatError(400, "The legacy functions field is not supported; send tools instead")
    tools = body.get("tools")
    if tools is not None and (not isinstance(tools, list) or len(tools) > MAX_TOOLS):
        raise CompatError(400, f"tools must be a list of at most {MAX_TOOLS} tools")
    if body.get("n") not in (None, 1):
        raise CompatError(400, "Only n=1 is supported")
    requested = body.get("max_completion_tokens", body.get("max_tokens"))
    if requested is not None and (type(requested) is not int or requested < 1):
        raise CompatError(400, "max_tokens must be a positive integer")
    max_tokens = min(requested or 8000, MAX_OUTPUT_TOKENS)
    model = body.get("model")
    mode = _mode_for(model)
    if tools:
        messages = _tool_messages(body.get("messages"))
        prompt_messages = [m for m in messages if m.get("role") == "user" and isinstance(m.get("content"), str)]
    else:
        messages = _messages(body.get("messages"))
        prompt_messages = messages
    uid, tenant = ctx["uid"], ctx["tenant"]
    assistant.authorize(uid, tenant)
    if not assistant.enabled():
        raise RuntimeError("Assistant disabled")
    mode, allow_cloud = ai_router.resolve_mode(tenant, mode)
    prompt = next((m["content"] for m in reversed(prompt_messages) if m["role"] == "user"), "")
    task = "code" if tools and not prompt else ai_router.classify(prompt)
    if ctx.get("helper"):
        task = "research"  # the words of the task say nothing about the step; the low-cost models do these well
        since = [m["role"] for m in messages[max(i for i, m in enumerate(messages) if m["role"] == "user"):]]
        if tools and (since.count("assistant") >= HELPER_STEPS or since.count("tool") >= HELPER_LOOKUPS or len(json.dumps(messages, ensure_ascii=False)) >= HELPER_CHARS):
            messages, body = messages + [{"role": "user", "content": ANSWER_NOW}], {**body, "tool_choice": "none"}
        if ai_budget.used_up(tenant):
            raise RuntimeError("Daily AI quota reached")  # Aadhi's own small model would take hours for these long conversations
    ai_router.candidates(mode, task, allow_cloud=allow_cloud)  # rejects unavailable providers before any work
    assistant._acquire()
    try:
        # One task of a helper is dozens of requests: a few would use up the day's number. Its limits are the money and the steps.
        assistant.reserve_usage(uid, tenant, count=not (ctx.get("helper") and allow_cloud))
    except BaseException:
        assistant._slots.release()
        raise
    extra = {k: body[k] for k in TOOL_FIELDS if k in body} if tools else None
    return {"model": model, "mode": mode, "allow_cloud": allow_cloud, "messages": messages, "task": task, "tools": extra,
            "max_tokens": max_tokens, "id": "chatcmpl-" + uuid.uuid4().hex, "created": int(time.time()), "ctx": ctx}


def events(request):
    """Router events for a prepared request. Releases the slot when done."""
    try:
        yield from ai_router.stream(request["messages"], mode=request["mode"], task=request["task"],
                                    max_tokens=request["max_tokens"], allow_cloud=request["allow_cloud"], tenant=request["ctx"]["tenant"])
        assistant.authorize(request["ctx"]["uid"], request["ctx"]["tenant"])
    finally:
        assistant._slots.release()


def _timeout(provider):
    """Agent turns send long prompts (tool schemas, history); on the CPU model the prompt alone can take
    minutes before the first token, so local agent calls get a longer socket timeout than chat."""
    if provider == "local":
        return max(ai_router._timeouts(provider), float(os.environ.get("AADHI_AGENT_LOCAL_TIMEOUT_SECONDS", "900")))
    return ai_router._timeouts(provider)


KEEPALIVE_SECONDS = 10


def with_keepalive(chunks, interval=None):
    """Pass SSE chunks through, sending an SSE comment while the model is still thinking.

    Proxies and HTTP clients drop streams that stay silent for minutes (seen as broken pipes every
    3 minutes on the CPU model); a comment line keeps the connection alive and clients ignore it.
    """
    interval = interval or KEEPALIVE_SECONDS
    items = queue.Queue()
    done = object()

    def pump():
        try:
            for chunk in chunks:
                items.put(chunk)
        except BaseException as exc:  # surfaced to the consumer below
            items.put(exc)
        finally:
            items.put(done)

    threading.Thread(target=pump, name="sse-keepalive", daemon=True).start()
    while True:
        try:
            item = items.get(timeout=interval)
        except queue.Empty:
            yield ": keep-alive\n\n"
            continue
        if item is done:
            return
        if isinstance(item, BaseException):
            raise item
        yield item


# DeepSeek does this now and then when it is told to answer without tools: <｜｜DSML｜｜ invoke name="...">
_RAW_CALL = re.compile(r"<\s*[｜|]+\s*(DSML|tool)", re.I)


def tool_completion(request):
    """Run an agent turn with tools on the first healthy model in the plan. Returns OpenAI's chat.completion."""
    try:
        plan = ai_router.candidates(request["mode"], request["task"], allow_cloud=request["allow_cloud"])
        tenant = request["ctx"]["tenant"]
        within = [c for c in plan if not ai_budget.blocked(c[0], tenant)]
        if request["ctx"].get("helper") and any(c[0] != "local" for c in within):
            within = [c for c in within if c[0] != "local"]
        plan = within or plan  # past a spending cap: skip that provider while another model is left
        plan = [c for c in plan if ai_router.health.available(c[0])] + [c for c in plan if not ai_router.health.available(c[0])]
        body = {"messages": request["messages"], "max_tokens": request["max_tokens"], **request["tools"]}
        errors = []
        for provider, model, _ in plan:
            started = time.monotonic()
            try:
                result = ai_providers.chat_completion(provider, model, body, timeout=_timeout(provider), tenant=tenant)
            except ProviderError as exc:
                ai_router.health.failure(provider, exc)
                errors.append(f"{provider}/{model}: {exc}")
                continue
            ai_router.health.success(provider, time.monotonic() - started)
            choice = result["choices"][0]
            if not choice["message"].get("tool_calls") and _RAW_CALL.search(str(choice["message"].get("content") or "")):
                errors.append(f"{provider}/{model}: wrote a tool call as text")  # nobody can use that as an answer
                continue
            message = {k: v for k, v in choice["message"].items() if k in ("role", "content", "tool_calls")}
            message["role"] = "assistant"
            message.setdefault("content", None)
            usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
            assistant.authorize(request["ctx"]["uid"], request["ctx"]["tenant"])
            return {"id": request["id"], "object": "chat.completion", "created": request["created"], "model": request["model"],
                    "choices": [{"index": 0, "message": message,
                                 "finish_reason": "tool_calls" if message.get("tool_calls") else (choice.get("finish_reason") or "stop")}],
                    "usage": {k: usage.get(k, 0) for k in ("prompt_tokens", "completion_tokens", "total_tokens")},
                    "aadhi_route": {"provider": provider, "model": model, "task": request["task"], "fallbacks": len(errors)}}
        raise ProviderError("All AI models failed: " + " | ".join(errors)[:900])
    finally:
        assistant._slots.release()


def tool_sse(request, on_error):
    """Streaming clients with tools get the finished turn as OpenAI chunks (content, then tool calls)."""
    try:
        result = tool_completion(request)
    except Exception as exc:
        status, message = on_error(exc)
        yield "data: " + json.dumps(error_body(message, "server_error" if status >= 500 else "invalid_request_error")) + "\n\n"
        yield "data: [DONE]\n\n"
        return
    message = result["choices"][0]["message"]
    base = {"id": result["id"], "object": "chat.completion.chunk", "created": result["created"], "model": result["model"]}
    delta = {"role": "assistant", "content": message.get("content") or ""}
    yield "data: " + json.dumps({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}, ensure_ascii=False) + "\n\n"
    if message.get("tool_calls"):
        calls = [{"index": i, **call} for i, call in enumerate(message["tool_calls"])]
        yield "data: " + json.dumps({**base, "choices": [{"index": 0, "delta": {"tool_calls": calls}, "finish_reason": None}]}, ensure_ascii=False) + "\n\n"
    yield "data: " + json.dumps({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": result["choices"][0]["finish_reason"]}],
                                 "usage": result["usage"], "aadhi_route": result["aadhi_route"]}) + "\n\n"
    yield "data: [DONE]\n\n"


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
