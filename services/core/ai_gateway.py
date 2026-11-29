"""Server-configured model gateway; never accepts endpoint URLs from customers."""
import json
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

from urllib.parse import urlsplit

def available_models():
    default=os.environ.get("AADHI_AI_MODEL","qwen3:8b")
    extra=os.environ.get("AADHI_AI_ALLOWED_MODELS","").split(",")
    return list(dict.fromkeys([default]+[m.strip() for m in extra if m.strip() and len(m.strip())<=200]))[:30]

def generate(messages,model=None):
    provider=os.environ.get("AADHI_AI_PROVIDER","ollama")
    if provider not in ("ollama","openai"):
        raise ValueError("Unsupported provider")
    base=os.environ.get("AADHI_AI_BASE_URL","http://127.0.0.1:11434").rstrip("/")
    model=model if model is not None else available_models()[0]
    if model not in available_models():
        raise ValueError("Model not allowed")
    url=urlsplit(base)
    if url.scheme not in ("http","https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("Invalid configured model endpoint")
    headers={"Content-Type":"application/json"}
    if provider=="openai":
        if url.scheme!="https":
            raise ValueError("External provider requires HTTPS")
        headers["Authorization"]="Bearer "+os.environ["AADHI_AI_API_KEY"]
    endpoint=base+("/api/chat" if provider=="ollama" else "/chat/completions")
    payload={"model":model,"messages":messages,"stream":False}
    request=Request(endpoint,data=json.dumps(payload).encode(),headers=headers,method="POST")
    with build_opener(NoRedirect()).open(request,timeout=90) as response:
        raw=response.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError("Model response too large")
        result=json.loads(raw)
    answer=result["message"]["content"] if provider=="ollama" else result["choices"][0]["message"]["content"]
    if not isinstance(answer,str) or not answer.strip():
        raise ValueError("Invalid model response")
    return answer
