import os
import time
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

def reserve_usage(uid,tenant):
    limit=int(os.environ.get("AADHI_ASSISTANT_DAILY_LIMIT","100"))
    if not 1<=limit<=100000:
        raise RuntimeError("Invalid assistant quota configuration")
    day=int(time.time()//86400)
    with storage.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        identity.require_membership(db,uid,tenant)
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        row=db.execute("SELECT requests FROM assistant_usage WHERE tenant_id=? AND day=?",(tenant,day)).fetchone()
        if row and row["requests"]>=limit:
            raise RuntimeError("Assistant daily quota reached")
        if row:
            db.execute("UPDATE assistant_usage SET requests=requests+1 WHERE tenant_id=? AND day=?",(tenant,day))
        else:
            db.execute("INSERT INTO assistant_usage(tenant_id,day,requests) VALUES(?,?,1)",(tenant,day))

def ask(uid,tenant,prompt,model=None,history=None):
    authorize(uid,tenant)
    if not enabled():
        raise RuntimeError("Assistant disabled")
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>4000:
        raise ValueError("Invalid prompt")
    if not _slots.acquire(blocking=False):
        raise RuntimeError("Assistant busy")
    try:
        reserve_usage(uid,tenant)
        messages=[{"role":"system","content":"You are AADHI's text assistant. You have no browser access or execution tools. Do not claim to perform actions. Format answers in Markdown when it helps (short headings, lists, tables, code blocks)."}]
        # Earlier turns of the same conversation, newest last, trimmed to a safe size.
        turns=[t for t in (history or []) if isinstance(t,dict) and t.get("role") in ("user","assistant") and isinstance(t.get("content"),str) and t["content"].strip()][-12:]
        budget=12000
        kept=[]
        for turn in reversed(turns):
            text=turn["content"][:4000]
            if budget-len(text)<0:
                break
            budget-=len(text)
            kept.append({"role":turn["role"],"content":text})
        messages+=list(reversed(kept))+[{"role":"user","content":prompt}]
        answer=ai_gateway.generate(messages) if model is None else ai_gateway.generate(messages,model=model)
        if not isinstance(answer,str) or not answer.strip() or len(answer)>32000:
            raise ValueError("Invalid model response")
        authorize(uid,tenant)
        return {"answer":answer,"scope":"text_only"}
    finally:
        _slots.release()
