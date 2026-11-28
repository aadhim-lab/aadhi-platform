"""Tenant-scoped job drafts. Execution is intentionally not enabled."""
import uuid
from .storage import connection
from .identity import require_membership

def create_draft(user_id,tenant_id,description,path=None):
    description=description.strip()
    if not 1<=len(description)<=10000:
        raise ValueError("Invalid description")
    job_id=str(uuid.uuid4())
    with connection(path) as db:
        require_membership(db,user_id,tenant_id)
        db.execute("INSERT INTO jobs(id,tenant_id,created_by,description) VALUES (?,?,?,?)",(job_id,tenant_id,user_id,description))
    return job_id

def list_jobs(user_id,tenant_id,path=None):
    with connection(path) as db:
        require_membership(db,user_id,tenant_id)
        return [dict(row) for row in db.execute("SELECT id,description,status,created_at FROM jobs WHERE tenant_id=? ORDER BY created_at DESC,id LIMIT 100",(tenant_id,))]
