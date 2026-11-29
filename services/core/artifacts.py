"""Tenant-scoped immutable source artifacts. No generated code is executed."""
import json
import hashlib
import uuid
from .storage import connection
from .identity import require_membership
from .application_factory import blueprint, source, validate_files

def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS artifacts (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
        plan_id TEXT NOT NULL REFERENCES plans(id), blueprint TEXT NOT NULL,
        files TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL)""")

def create(uid,tenant,pid):
    with connection() as db:
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        row=db.execute("SELECT j.description FROM plans p JOIN jobs j ON p.job_id=j.id AND p.tenant_id=j.tenant_id WHERE p.id=? AND p.tenant_id=? AND p.status='approved'",(pid,tenant)).fetchone()
        if not row:
            raise LookupError("Approved plan required")
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
    design=blueprint(row["description"])
    bundle=source(design)
    payload=json.dumps(validate_files(bundle["files"]),sort_keys=True)
    digest=hashlib.sha256(payload.encode()).hexdigest()
    aid=str(uuid.uuid4())
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,uid,tenant) not in ("owner","admin") or db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Generation stopped")
        db.execute("INSERT INTO artifacts VALUES (?,?,?,?,?,?,?)",(aid,tenant,pid,json.dumps(design),payload,digest,"untrusted_source"))
    return {"id":aid,"digest":digest,"status":"untrusted_source"}

def get(uid,tenant,aid):
    with connection() as db:
        require_membership(db,uid,tenant)
        row=db.execute("SELECT id,blueprint,files,digest,status FROM artifacts WHERE id=? AND tenant_id=?",(aid,tenant)).fetchone()
        if not row:
            raise LookupError("Artifact not found")
        result=dict(row)
        if hashlib.sha256(result["files"].encode()).hexdigest()!=result["digest"]:
            raise ValueError("Artifact integrity check failed")
        validate_files(json.loads(result["files"]))
        return result

def list_artifacts(uid,tenant):
    with connection() as db:
        require_membership(db,uid,tenant)
        return [dict(row) for row in db.execute(
            "SELECT id,plan_id,digest,status FROM artifacts WHERE tenant_id=? ORDER BY id LIMIT 100",(tenant,))]
