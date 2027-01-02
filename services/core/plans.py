import json
import uuid
from .storage import connection
from .identity import require_membership
from .orchestrator import plan
from .business_preview import crm_preview, erp_preview, inventory_reconciliation, purchase_order_receipts, invoice_three_way_match

def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS plans (
        id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
        tenant_id TEXT NOT NULL REFERENCES tenants(id), body TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('requires_review','approved','rejected')),
        reviewed_by TEXT REFERENCES users(id))""")

def create(uid,tenant,job,catalogue,agent_id=None):
    with connection() as db:
        require_membership(db,uid,tenant)
        row=db.execute("SELECT description FROM jobs WHERE id=? AND tenant_id=?",(job,tenant)).fetchone()
        if not row:
            raise LookupError("Job not found")
        description=row["description"]
    if agent_id is None:
        result=plan(description,catalogue)
    else:
        from .erp_agent import current_tenant
        scope=current_tenant.set(tenant)
        try:
            step=manual_step(agent_id,description)
        finally:
            current_tenant.reset(scope)
        result={"status":"requires_review","steps":[step]}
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


def validate_erp(task):
    from .erp_agent import is_review_task, validate_review_task
    return validate_review_task(task) if is_review_task(task) else erp_preview(task)

def manual_step(agent_id,task):
    from .runtime import factory, numeric_analysis, transform_records, forecast, _looks_structured
    from .orchestrator import coerce_task
    task=coerce_task(agent_id,task)
    step={"agent_id":agent_id,"task":task,"status":"proposed"}
    if not task.strip() or factory().prepare({"status":"approved","steps":[step]})["status"]!="ready":
        raise ValueError("Selected agent is unavailable or task is empty")
    validate={"26":crm_preview,"27":validate_erp,"29":invoice_three_way_match,"30":inventory_reconciliation,"31":purchase_order_receipts,"55":transform_records,"56":numeric_analysis,"57":forecast}.get(agent_id)
    # Structured agents also accept plain-language requests (answered by the agent as an expert).
    if validate and (agent_id in ("55","56","57") or _looks_structured(task)):
        validate(task)
    return step

def revision_steps(steps):
    from .runtime import resolve_task, transform_records
    validated=[]
    projections=[]
    for step in steps:
        index=len(validated)
        body={"steps":validated+[step]}
        resolved=resolve_task(body,index,projections)["steps"][index]
        sanitized=manual_step(resolved["agent_id"],resolved["task"])
        validated.append({**sanitized,"task":step["task"]})
        projections.append(transform_records(step["task"]) if step["agent_id"]=="55" else None)
    return validated

def revise(uid,tenant,pid,steps):
    revision=str(uuid.uuid4())
    with connection() as db:
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Plan editing requires administrator")
        row=db.execute("SELECT job_id FROM plans WHERE id=? AND tenant_id=? AND status='requires_review'",(pid,tenant)).fetchone()
        if not row:
            raise LookupError("Pending plan not found")
        from .erp_agent import current_tenant
        scope=current_tenant.set(tenant)
        try:
            body=revision_steps(steps)
        finally:
            current_tenant.reset(scope)
        db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                   (revision,row["job_id"],tenant,json.dumps(body),"requires_review"))
    return {"id":revision,"status":"requires_review","steps":body}
