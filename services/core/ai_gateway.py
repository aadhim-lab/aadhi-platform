"""Server-configured model gateway; never accepts endpoint URLs from customers."""
import json
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

from urllib.parse import urlsplit

def _default_models():
    default=os.environ.get("AADHI_AI_MODEL","qwen3:8b")
    extra=os.environ.get("AADHI_AI_ALLOWED_MODELS","").split(",")
    return list(dict.fromkeys([default]+[m.strip() for m in extra if m.strip() and len(m.strip())<=200]))[:30]

def routes():
    raw=json.loads(os.environ.get("AADHI_AI_ROUTES") or "{}")
    if not isinstance(raw,dict) or len(raw)>20:
        raise ValueError("Invalid model routes")
    for alias,route in raw.items():
        if not alias or len(alias)>200 or alias in _default_models() or not isinstance(route,dict):
            raise ValueError("Invalid model alias")
        needed=("model",) if route.get("provider")=="anthropic" else ("base_url","model")
        if route.get("provider") not in ("ollama","openai","anthropic") or not all(isinstance(route.get(k),str) and route[k] for k in needed):
            raise ValueError("Invalid model route")
        if "think" in route and (route["provider"]!="ollama" or type(route["think"]) is not bool):
            raise ValueError("Route thinking requires an Ollama boolean")
    return raw

def available_models():
    return _default_models()+list(routes())

def _anthropic(messages,model,key_env,timeout,max_tokens):
    """Claude through the official Anthropic SDK; streams so long outputs don't hit HTTP timeouts."""
    import anthropic
    client=anthropic.Anthropic(api_key=os.environ[key_env],timeout=timeout,max_retries=2)
    system="\n\n".join(m["content"] for m in messages if m["role"]=="system")
    turns=[{"role":m["role"],"content":m["content"]} for m in messages if m["role"]!="system"]
    options={"effort":os.environ.get("AADHI_ANTHROPIC_EFFORT","medium")}
    with client.beta.messages.stream(model=model,max_tokens=max_tokens,system=system or anthropic.omit,messages=turns,
            output_config=options,betas=["server-side-fallback-2026-07-01"],fallbacks="default") as stream:
        response=stream.get_final_message()
    if response.stop_reason=="refusal":
        raise ValueError("The model declined this request")
    if response.stop_reason=="max_tokens":
        raise ValueError("Model response was cut off")
    return "".join(block.text for block in response.content if block.type=="text")

ROUTER_MODES=("auto","aadhi","claude","openai","deepseek","ollama_cloud","local")

def _router_mode(model):
    if model is None:
        from . import ai_router
        # The organization's choice (ai_plans) when known, else AADHI_AI_DEFAULT_MODE.
        return ai_router.tenant_policy()["default_mode"] if ai_router.cloud_configured() else None
    if model in ROUTER_MODES or (":" in model and model.split(":",1)[0] in ROUTER_MODES[2:]):
        return model
    return None

def _strip_fences(text):
    text=text.strip()
    if text.startswith("```"):
        text=text.split("\n",1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text=text.rstrip()[:-3]
    return text.strip()

def generate(messages,model=None,*,timeout=None,json_output=False,max_tokens=16000,think=None,task=None):
    """Return one model answer. With cloud providers configured, requests without an explicit
    model go through the multi-model router (fast, with fallback across providers), which guesses the kind
    of work from the last message unless `task` (one of ai_router.TASKS) names it."""
    mode=_router_mode(model)
    if mode:
        from . import ai_router
        if json_output:
            messages=list(messages)+[{"role":"system","content":"Respond with only valid JSON. No prose, no Markdown, no code fences."}]
        answer,_=ai_router.complete(messages,mode=mode,task=task,max_tokens=max_tokens)
        if not answer.strip():
            raise ValueError("Invalid model response")
        return _strip_fences(answer) if json_output else answer
    provider=os.environ.get("AADHI_AI_PROVIDER","ollama")
    base=os.environ.get("AADHI_AI_BASE_URL","http://127.0.0.1:11434").rstrip("/")
    model=model if model is not None else available_models()[0]
    if model not in available_models():
        raise ValueError("Model not allowed")
    route=routes().get(model)
    key_env="AADHI_AI_API_KEY"
    if route:
        provider=route["provider"]
        base=route.get("base_url",base).rstrip("/")
        model=route["model"]
        key_env=route.get("key_env","AADHI_AI_API_KEY")
    if provider not in ("ollama","openai","anthropic"):
        raise ValueError("Unsupported provider")
    if provider=="anthropic":
        key_env=key_env if route else "AADHI_AI_API_KEY"
        answer=_anthropic(messages,model,key_env,timeout or 240,max_tokens)
        if not answer.strip():
            raise ValueError("Invalid model response")
        return answer
    url=urlsplit(base)
    if url.scheme not in ("http","https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("Invalid configured model endpoint")
    headers={"Content-Type":"application/json"}
    if provider=="openai":
        if url.scheme!="https":
            raise ValueError("External provider requires HTTPS")
        headers["Authorization"]="Bearer "+os.environ[key_env]
    endpoint=base+("/api/chat" if provider=="ollama" else "/chat/completions")
    payload={"model":model,"messages":messages,"stream":False}
    if provider=="ollama" and json_output:
        payload["format"]="json"
    if provider=="ollama":
        # Keep the model loaded between requests; Ollama unloads idle models after 5 minutes
        # by default, and the cold reload made the next request time out (the "502 after a pause").
        from .ai_providers import ollama_keep_alive
        payload["keep_alive"]=ollama_keep_alive()
        if route:
            if "think" in route:
                payload["think"]=route["think"]
        else:
            env_think=os.environ.get("AADHI_OLLAMA_THINK","")
            if env_think:
                if env_think not in ("true","false"):
                    raise ValueError("AADHI_OLLAMA_THINK must be true or false")
                payload["think"]=env_think=="true"
        if think is not None and not (route and "think" in route):
            payload["think"]=bool(think)  # short jobs (an email, a label) skip the reasoning pass
    if provider=="ollama" and os.environ.get("AADHI_OLLAMA_NUM_CTX"):
        # Ollama's default 4096-token window truncates whole-app generations; keep one value for
        # every request so the model is not reloaded between calls.
        payload["options"]={"num_ctx":max(2048,min(int(os.environ["AADHI_OLLAMA_NUM_CTX"]),131072))}
    if timeout is None:
        timeout=float(os.environ.get("AADHI_LOCAL_TIMEOUT_SECONDS","180")) if provider=="ollama" else 90
    request=Request(endpoint,data=json.dumps(payload).encode(),headers=headers,method="POST")
    with build_opener(NoRedirect()).open(request,timeout=timeout) as response:
        raw=response.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError("Model response too large")
        result=json.loads(raw)
    answer=result["message"]["content"] if provider=="ollama" else result["choices"][0]["message"]["content"]
    if not isinstance(answer,str) or not answer.strip():
        raise ValueError("Invalid model response")
    return answer
