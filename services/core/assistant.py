import os
from threading import BoundedSemaphore
from . import ai_gateway, storage, identity

_slots=BoundedSemaphore(2)

def enabled():
    return os.environ.get("AADHI_ASSISTANT_ENABLED")=="1"

def authorize(uid,tenant):
    with storage.connection() as db:
        identity.require_membership(db,uid,tenant)
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")

def ask(uid,tenant,prompt,model=None):
    authorize(uid,tenant)
    if not enabled():
        raise RuntimeError("Assistant disabled")
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>4000:
        raise ValueError("Invalid prompt")
    if not _slots.acquire(blocking=False):
        raise RuntimeError("Assistant busy")
    try:
        messages=[{"role":"system","content":"You are AADHI's text assistant. You have no browser access or execution tools. Do not claim to perform actions."},{"role":"user","content":prompt}]
        answer=ai_gateway.generate(messages) if model is None else ai_gateway.generate(messages,model=model)
        if not isinstance(answer,str) or not answer.strip() or len(answer)>32000:
            raise ValueError("Invalid model response")
        authorize(uid,tenant)
        return {"answer":answer,"scope":"text_only"}
    finally:
        _slots.release()
