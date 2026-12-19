"""Tenant-scoped job drafts. Execution is intentionally not enabled."""
import uuid
from .storage import connection
from .identity import require_membership

SOURCES=("tasks","erp","builder","agent")

def create_draft(user_id,tenant_id,description,path=None,source="tasks"):
    if source not in SOURCES:
        raise ValueError("Invalid source")
    description=description.strip()
    if not 1<=len(description)<=10000:
        raise ValueError("Invalid description")
    job_id=str(uuid.uuid4())
    with connection(path) as db:
        require_membership(db,user_id,tenant_id)
        db.execute("INSERT INTO jobs(id,tenant_id,created_by,description,source) VALUES (?,?,?,?,?)",(job_id,tenant_id,user_id,description,source))
    return job_id

def list_jobs(user_id,tenant_id,path=None,source="tasks"):
    with connection(path) as db:
        require_membership(db,user_id,tenant_id)
        if source=="all":
            rows=db.execute("SELECT id,description,status,created_at,source FROM jobs WHERE tenant_id=? ORDER BY created_at DESC,id LIMIT 100",(tenant_id,))
        else:
            rows=db.execute("SELECT id,description,status,created_at,source FROM jobs WHERE tenant_id=? AND source=? ORDER BY created_at DESC,id LIMIT 100",(tenant_id,source))
        return [dict(row) for row in rows]
