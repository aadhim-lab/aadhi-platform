import json
import uuid
from .storage import connection
from .identity import require_membership
from .orchestrator import plan

def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS plans (
        id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
        tenant_id TEXT NOT NULL REFERENCES tenants(id), body TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('requires_review','approved','rejected')),
        reviewed_by TEXT REFERENCES users(id))""")

def create(uid,tenant,job,catalogue):
    with connection() as db:
        require_membership(db,uid,tenant)
        row=db.execute("SELECT description FROM jobs WHERE id=? AND tenant_id=?",(job,tenant)).fetchone()
        if not row:
            raise LookupError("Job not found")
        description=row["description"]
    result=plan(description,catalogue)
    pid=str(uuid.uuid4())
    with connection() as db:
        require_membership(db,uid,tenant)
        db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",(pid,job,tenant,json.dumps(result["steps"]),"requires_review"))
    return {"id":pid,**result}

def list_plans(uid,tenant,job):
    with connection() as db:
        require_membership(db,uid,tenant)
        return [{"id":r["id"],"status":r["status"],"steps":json.loads(r["body"])} for r in db.execute("SELECT id,status,body FROM plans WHERE tenant_id=? AND job_id=?",(tenant,job))]

def review(uid,tenant,pid,decision):
    if decision not in ("approved","rejected"):
        raise ValueError("Invalid decision")
    with connection() as db:
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Review requires administrator")
        result=db.execute("UPDATE plans SET status=?,reviewed_by=? WHERE id=? AND tenant_id=? AND status='requires_review'",(decision,uid,pid,tenant))
        if result.rowcount!=1:
            raise LookupError("Pending plan not found")
    return {"id":pid,"status":decision}
