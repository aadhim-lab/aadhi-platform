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
        if route.get("provider") not in ("ollama","openai") or not all(isinstance(route.get(k),str) and route[k] for k in ("base_url","model")):
            raise ValueError("Invalid model route")
        if "think" in route and (route["provider"]!="ollama" or type(route["think"]) is not bool):
            raise ValueError("Route thinking requires an Ollama boolean")
    return raw

def available_models():
    return _default_models()+list(routes())

ROUTER_MODES=("auto","aadhi","claude","openai","deepseek","local")

def _router_mode(model):
    if model is None:
        from . import ai_router
        # The organization's choice (ai_plans) when known, else AADHI_AI_DEFAULT_MODE.
        return ai_router.tenant_policy()["default_mode"] if ai_router.cloud_configured() else None
    if model in ROUTER_MODES or (":" in model and model.split(":",1)[0] in ROUTER_MODES[2:]):
        return model
    return None

def generate(messages,model=None,*,timeout=None):
    """Return one model answer. With cloud providers configured, requests without an explicit
    model go through the multi-model router (fast, with fallback across providers)."""
    mode=_router_mode(model)
    if mode:
        from . import ai_router
        answer,_=ai_router.complete(messages,mode=mode)
        if not answer.strip():
            raise ValueError("Invalid model response")
        return answer
    provider=os.environ.get("AADHI_AI_PROVIDER","ollama")
    base=os.environ.get("AADHI_AI_BASE_URL","http://127.0.0.1:11434").rstrip("/")
    model=model if model is not None else available_models()[0]
    if model not in available_models():
        raise ValueError("Model not allowed")
    route=routes().get(model)
    key_env="AADHI_AI_API_KEY"
    if route:
        provider=route["provider"]
        base=route["base_url"].rstrip("/")
        model=route["model"]
        key_env=route.get("key_env","AADHI_AI_API_KEY")
    if provider not in ("ollama","openai"):
        raise ValueError("Unsupported provider")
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
    if provider=="ollama":
        # Keep the model loaded between requests; Ollama unloads idle models after 5 minutes
        # by default, and the cold reload made the next request time out (the "502 after a pause").
        from .ai_providers import ollama_keep_alive
        payload["keep_alive"]=ollama_keep_alive()
        if route:
            if "think" in route:
                payload["think"]=route["think"]
        else:
            think=os.environ.get("AADHI_OLLAMA_THINK","")
            if think:
                if think not in ("true","false"):
                    raise ValueError("AADHI_OLLAMA_THINK must be true or false")
                payload["think"]=think=="true"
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
