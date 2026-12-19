"""Single-worker preview queue; handlers must be side-effect-free."""
import json
import os
import math
import statistics
import time
import uuid
from .storage import connection
from .identity import require_membership
from .agent_factory import AgentFactory, Capability
from .ai_gateway import generate
from .business_preview import crm_preview, erp_preview, inventory_reconciliation, purchase_order_receipts, invoice_three_way_match

def analyze(task):
    return {"analysis":generate([{"role":"system","content":"Analyze requirements. Return scope, constraints, acceptance criteria and open questions. Do not execute actions."},{"role":"user","content":task}])}

def numeric_analysis(task):
    """Bounded descriptive statistics for explicitly supplied JSON numbers."""
    if not isinstance(task,str) or len(task)>10000:
        raise ValueError("Invalid numeric input")
    values=json.loads(task)
    if not isinstance(values,list) or not 1<=len(values)<=1000:
        raise ValueError("Expected JSON array of 1 to 1000 numbers")
    if any(type(v) not in (int,float) or abs(v)>1e100 or not math.isfinite(v) for v in values):
        raise ValueError("Expected finite bounded numbers")
    return {"scope":"descriptive_statistics","count":len(values),"min":min(values),"max":max(values),"sum":math.fsum(values),"mean":statistics.mean(values),"median":statistics.median(values)}

def transform_records(task):
    """Project selected columns from bounded JSON records, without external I/O."""
    if not isinstance(task,str) or len(task)>10000:
        raise ValueError("Invalid transformation input")
    data=json.loads(task)
    if not isinstance(data,dict) or set(data)!={"records","columns"}:
        raise ValueError("Expected records and columns")
    rows,columns=data["records"],data["columns"]
    if not isinstance(columns,list) or not 1<=len(columns)<=30 or any(not isinstance(c,str) or not 1<=len(c)<=100 for c in columns) or len(set(columns))!=len(columns):
        raise ValueError("Invalid columns")
    if not isinstance(rows,list) or len(rows)>500:
        raise ValueError("Invalid records")
    for row in rows:
        if not isinstance(row,dict) or any(c not in row for c in columns):
            raise ValueError("Missing required column")
        for value in row.values():
            if type(value) not in (str,int,float,bool,type(None)) or (type(value) in (int,float) and (abs(value)>1e100 or not math.isfinite(value))):
                raise ValueError("Expected bounded scalar values")
    return {"scope":"column_projection","count":len(rows),"columns":columns,"records":[{c:row[c] for c in columns} for row in rows]}

def forecast(task):
    """Explicit baseline forecast using least-squares linear trend."""
    if not isinstance(task,str) or len(task)>10000:
        raise ValueError("Invalid forecast input")
    data=json.loads(task)
    if not isinstance(data,dict) or set(data)!={"history","periods"}:
        raise ValueError("Expected history and periods")
    values,periods=data["history"],data["periods"]
    if type(periods) is not int or not 1<=periods<=30 or not isinstance(values,list) or not 3<=len(values)<=500:
        raise ValueError("Invalid forecast dimensions")
    if any(type(v) not in (int,float) or abs(v)>1e100 or not math.isfinite(v) for v in values):
        raise ValueError("Expected finite bounded history")
    slope,intercept=statistics.linear_regression(range(len(values)),values)
    return {"scope":"linear_trend_baseline","history_count":len(values),"forecast":[intercept+slope*i for i in range(len(values),len(values)+periods)],"slope":slope}

def erp_task(task):
    from .erp_agent import is_review_task, operations_review
    return operations_review(task) if is_review_task(task) else erp_preview(task)

def factory():
    return AgentFactory([Capability("26",crm_preview), Capability("27",erp_task), Capability("29",invoice_three_way_match), Capability("30",inventory_reconciliation), Capability("31",purchase_order_receipts), Capability("57",forecast), Capability("55",transform_records), Capability("56",numeric_analysis), Capability("2",analyze), *[Capability(str(i), lambda task, role=role: {"output":generate([{"role":"system","content":role+". Produce advisory text only; do not execute actions."},{"role":"user","content":task}])}) for i,role in [(3,"Business analysis"),(4,"Solution architecture"),(5,"Task decomposition"),(18,"UI UX design"),(20,"Code review recommendations"),(22,"Software refactoring recommendations"),(23,"API design"),(24,"Database design"),(98,"QA orchestration planning"),(99,"Functional test design")]]])

def initialize():
    with connection() as db:
        db.execute("CREATE TABLE IF NOT EXISTS tenant_stop (tenant_id TEXT PRIMARY KEY REFERENCES tenants(id))")
        db.execute("""CREATE TABLE IF NOT EXISTS execution_queue (
        id TEXT PRIMARY KEY, plan_id TEXT NOT NULL UNIQUE REFERENCES plans(id),
        tenant_id TEXT NOT NULL REFERENCES tenants(id), body TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'queued', step INTEGER NOT NULL DEFAULT 0,
        attempts INTEGER NOT NULL DEFAULT 0, available_at REAL NOT NULL,
        lease_until REAL, lease_token TEXT, results TEXT NOT NULL DEFAULT '[]',
        error TEXT)""")
        if os.environ.get("AADHI_DATABASE_URL"):
            columns={r["column_name"] for r in db.execute("SELECT column_name FROM information_schema.columns WHERE table_name='execution_queue'")}
        else:
            columns={r[1] for r in db.execute("PRAGMA table_info(execution_queue)")}
        for column in ("enqueued_at","finished_at"):
            if column not in columns:
                db.execute(f"ALTER TABLE execution_queue ADD COLUMN {column} BIGINT")

def enqueue(uid,tenant,pid,registry=None):
    registry=registry or factory()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        row=db.execute("SELECT body,status FROM plans WHERE id=? AND tenant_id=?",(pid,tenant)).fetchone()
        if not row:
            raise LookupError("Plan not found")
        body={"status":row["status"],"steps":json.loads(row["body"])}
        if registry.prepare(body)["status"]!="ready":
            raise ValueError("Plan contains unavailable capabilities")
        existing=db.execute("SELECT id,status FROM execution_queue WHERE plan_id=?",(pid,)).fetchone()
        if existing:
            return dict(existing)
        rid=str(uuid.uuid4())
        db.execute("INSERT INTO execution_queue(id,plan_id,tenant_id,body,available_at,enqueued_at) VALUES (?,?,?,?,?,?)",(rid,pid,tenant,json.dumps(body),time.time(),int(time.time()*1000)))
        return {"id":rid,"status":"queued"}

def claim():
    now=time.time()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE execution_queue SET status='failed',error='Retry limit reached' WHERE status='running' AND lease_until<=? AND attempts>=3",(now,))
        row=db.execute("""SELECT * FROM execution_queue WHERE attempts<3 AND tenant_id NOT IN (SELECT tenant_id FROM tenant_stop) AND
        ((status='queued' AND available_at<=?) OR (status='running' AND lease_until<=?))
        ORDER BY available_at,id LIMIT 1""",(now,now)).fetchone()
        if not row:
            return None
        token=str(uuid.uuid4())
        db.execute("UPDATE execution_queue SET status='running',attempts=attempts+1,lease_until=?,lease_token=? WHERE id=?",(now+180,token,row["id"]))
        return {**dict(row),"lease_token":token,"attempts":row["attempts"]+1}

def resolve_task(body,index,results):
    """Resolve explicit, approved bindings to an earlier projection in the same run."""
    step=body["steps"][index]
    agent=str(step["agent_id"])
    if agent not in {"56","57"}:
        return body
    task=json.loads(step["task"])
    if not isinstance(task,dict) or (agent=="57" and "from_step" not in task):
        return body
    fields={"from_step","column"} if agent=="56" else {"from_step","column","periods"}
    if set(task)!=fields or type(task["from_step"]) is not int or not 0<=task["from_step"]<index or not isinstance(task["column"],str):
        raise ValueError("Invalid result binding")
    source=task["from_step"]
    if str(body["steps"][source]["agent_id"])!="55" or len(results)!=index:
        raise ValueError("Invalid source step")
    previous=results[source]
    if not isinstance(previous,dict) or previous.get("scope")!="column_projection" or task["column"] not in previous["columns"]:
        raise ValueError("Invalid source column")
    values=[record[task["column"]] for record in previous["records"]]
    resolved=json.dumps(values if agent=="56" else {"history":values,"periods":task["periods"]})
    return {**body,"steps":[{**s,"task":resolved} if i==index else s for i,s in enumerate(body["steps"])]}

def run_once(registry=None):
    registry=registry or factory()
    row=claim()
    if not row:
        return False
    try:
        body=json.loads(row["body"])
        previous=json.loads(row["results"])
        from .erp_agent import current_tenant
        scope=current_tenant.set(row["tenant_id"])
        try:
            result=registry.execute_step(resolve_task(body,row["step"],previous),row["step"])
        finally:
            current_tenant.reset(scope)
        results=previous+[result]
        encoded=json.dumps(results)
        if len(encoded)>2_000_000:
            raise ValueError("Result limit exceeded")
        step=row["step"]+1
        status="succeeded" if step==len(body["steps"]) else "queued"
        with connection() as db:
            db.execute("UPDATE execution_queue SET status=?,step=?,results=?,attempts=0,available_at=?,lease_until=NULL,lease_token=NULL,error=NULL,finished_at=? WHERE id=? AND lease_token=? AND status='running'",(status,step,encoded,time.time(),int(time.time()*1000) if status=="succeeded" else None,row["id"],row["lease_token"]))
    except Exception:
        status="failed" if row["attempts"]>=3 else "queued"
        with connection() as db:
            db.execute("UPDATE execution_queue SET status=?,available_at=?,lease_until=NULL,lease_token=NULL,error='Capability execution failed',finished_at=? WHERE id=? AND lease_token=?",(status,time.time()+min(60,2**row["attempts"]),int(time.time()*1000) if status=="failed" else None,row["id"],row["lease_token"]))
    return True

def list_runs(uid,tenant,*,status=None):
    with connection() as db:
        require_membership(db,uid,tenant)
        query="SELECT id,plan_id,status,step,attempts,error,results FROM execution_queue WHERE tenant_id=?"
        params=(tenant,)
        if status is not None:
            query+=" AND status=?"
            params+=(status,)
        return [dict(row) for row in db.execute(query+" ORDER BY available_at DESC,id LIMIT 100",params)]

def control(uid,tenant,action,rid=None):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        if action=="stop":
            db.execute("INSERT OR IGNORE INTO tenant_stop VALUES (?)",(tenant,))
            db.execute("UPDATE execution_queue SET status='cancelled',lease_token=NULL WHERE tenant_id=? AND status IN ('queued','running')",(tenant,))
        elif action=="resume":
            db.execute("DELETE FROM tenant_stop WHERE tenant_id=?",(tenant,))
        elif action=="cancel":
            # A non-existent, cross-tenant or already completed run was not cancelled.
            result=db.execute("UPDATE execution_queue SET status='cancelled',lease_token=NULL,lease_until=NULL WHERE tenant_id=? AND id=? AND status IN ('queued','running')",(tenant,rid))
            return {"action":action,"cancelled":result.rowcount==1}
        else:
            raise ValueError("Invalid action")
    return {"action":action}

def get_run(uid,tenant,rid):
    with connection() as db:
        require_membership(db,uid,tenant)
        row=db.execute("SELECT id,plan_id,status,step,attempts,error,results FROM execution_queue WHERE tenant_id=? AND id=?",(tenant,rid)).fetchone()
    if not row:
        raise LookupError("Run not found")
    return {**dict(row),"results":json.loads(row["results"])}
