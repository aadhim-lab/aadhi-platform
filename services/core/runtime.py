"""Single-worker preview queue; handlers must be side-effect-free."""
import json
import logging
import os
import re
import math
import statistics
import time
import uuid
from .storage import connection
_log=logging.getLogger("aadhi.runtime")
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

def _looks_structured(task):
    """True when the task is JSON (the structured agents' native input)."""
    if not isinstance(task,str):
        return False
    try:
        json.loads(task)
        return True
    except ValueError:
        return False

WRITE_INTENT=re.compile(r"\b(add|create|insert|enter|post|register|update|upload|new)\b",re.I)
ACTION_AGENT={"26":"crm","27":"erp","29":"erp","30":"erp","31":"procurement"}

def _expert_prompt(agent):
    return (f"You are Aadhi's {agent['name']}, an expert in {agent.get('category','business operations')}. "
            "Produce a complete, practical deliverable for the request, written for a business user. Start with a short summary, "
            "then use well-structured Markdown: headings, bullet lists, numbered steps and tables where they help. "
            "When code, markup or configuration is requested, include complete, runnable files in fenced code blocks with the language "
            "named (for example ```html). When the request asks for a result (a report, summary, list, message, analysis or plan), "
            "deliver that result itself, not instructions on how someone could produce it. Add a short 'Next steps' section only when "
            "it genuinely helps. Never invent live figures (prices, exchange rates, weather, stock levels, news): say when such figures "
            "were not provided. Never claim you have executed actions in any external system.")

def _live_result(task):
    """Requests for live data (weather, exchange rates, website status, news, records in a connected
    system) are answered with that data, not with instructions on how to get it."""
    from . import live_sources
    from .email_delivery import current_run
    from .erp_agent import current_tenant
    run=current_run.get() or {}
    job=run.get("job")
    if job and job.strip()!=(task or "").strip() and live_sources.kind(job)!=live_sources.kind(task):
        # A step of a larger plan ("analyse competitor pricing ... currency ...") is written by the agent;
        # only a task that itself asks for live data is answered with that data.
        return None
    if job and live_sources.kind(task) is None and job.strip()!=(task or "").strip():
        return None  # records from connected systems only when the task itself is the request
    try:
        content=live_sources.fetch(task,run.get("uid"),current_tenant.get())
    except Exception as error:
        if live_sources.kind(task):
            raise ValueError(f"Could not read live data: {str(error)[:200]}") from error
        _log.info("Live records unavailable for the task",exc_info=True)
        return None
    if not content:
        return None
    return {"output":live_sources.markdown(content),"format":"markdown","source":content.get("source"),"table":(content.get("table") or [])[:100]}

def expert(agent,task):
    """Any catalogue role as an expert that writes a deliverable (Markdown, code blocks, tables).
    A request to send something to a named address is done, not described: the email is sent."""
    from .email_delivery import wants_any, task_step, current_run
    if wants_any(task) or wants_any((current_run.get() or {}).get("job") or ""):
        return task_step(task)
    live=_live_result(task)
    if live:
        return {**live,"agent":agent["name"]}
    from .ai_plans import model_for
    try:
        model=model_for(None)
    except Exception:
        model=None
    messages=[{"role":"system","content":_expert_prompt(agent)},{"role":"user","content":task}]
    timeout=float(os.environ.get("AADHI_AGENT_TIMEOUT","240"))
    text=_answer_text(generate(messages,model,timeout=timeout,max_tokens=8000))
    if not text:
        # A reasoning model can spend its whole budget thinking and answer nothing: ask again without thinking.
        _log.info("Empty answer from the model; retrying without thinking")
        text=_answer_text(generate(messages,model,timeout=timeout,max_tokens=8000,think=False))
    if not text:
        raise ValueError("The AI model returned an empty answer. The run will be retried.")
    return {"output":text,"format":"markdown","agent":agent["name"]}

def _answer_text(text):
    """The answer without any reasoning block ("<think>...</think>"), or "" when there is none."""
    text=str(text or "")
    if "<think>" in text and "</think>" not in text:
        return ""  # cut off while still thinking
    return text.split("</think>")[-1].strip()

def _require_output(result):
    """A step that succeeds must have produced something: an empty result is a failure, retried like any other."""
    def meaningful(value):
        if isinstance(value,str):
            return bool(value.strip())
        if isinstance(value,(list,dict)):
            return bool(value)
        return value is not None
    labels={"format","agent","source","model","next_action"}
    if isinstance(result,dict):
        empty=not any(meaningful(v) for k,v in result.items() if k not in labels)
    else:
        empty=not meaningful(result)
    if empty or (isinstance(result,dict) and "output" in result and not meaningful(result["output"])
                 and not any(meaningful(result.get(k)) for k in ("structured","data","records","items","table","delivered","files"))):
        raise ValueError("The agent returned an empty result. The run will be retried.")
    return result

def _structured_or_expert(agent_id,handler):
    """Structured agents take JSON; plain-language requests get an expert answer and, for
    write requests, a hand-off to the agent working inside the customer's own system."""
    def run(task):
        if _looks_structured(task):
            return handler(task)
        from .email_delivery import wants_any, task_step, current_run
        if wants_any(task) or wants_any((current_run.get() or {}).get("job") or ""):
            return task_step(task)
        agent=_catalogue().get(agent_id,{"name":"Agent "+agent_id})
        result=expert(agent,task)
        if agent_id in ACTION_AGENT and WRITE_INTENT.search(task or ""):
            result["next_action"]={"kind":"agent_action","agent":ACTION_AGENT[agent_id],"instruction":task[:2000],
                                   "label":"Do this in your connected system","path":"/actions"}
        return result
    return run

_CATALOGUE=None
def _catalogue():
    global _CATALOGUE
    if _CATALOGUE is None:
        from pathlib import Path
        path=Path(__file__).resolve().parents[2]/"agents"/"catalogue.json"
        try:
            _CATALOGUE={str(a["id"]):a for a in json.loads(path.read_text(encoding="utf-8"))}
        except (OSError,ValueError):
            _CATALOGUE={}
    return _CATALOGUE

# Agent 1 is the planner itself ("Let AI choose the agents"); it never runs as a step.
NOT_A_STEP={"1"}

def factory():
    structured={"26":crm_preview,"27":erp_task,"29":invoice_three_way_match,"30":inventory_reconciliation,"31":purchase_order_receipts}
    capabilities=[*(Capability(k,_structured_or_expert(k,v)) for k,v in structured.items()),
                  Capability("57",forecast),Capability("55",transform_records),Capability("56",numeric_analysis)]
    taken={c.agent_id for c in capabilities}
    for agent_id,agent in _catalogue().items():
        if agent_id not in taken and agent_id not in NOT_A_STEP:
            capabilities.append(Capability(agent_id,lambda task,agent=agent:expert(agent,task)))
    return AgentFactory(capabilities)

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
    from . import accounts
    ended=accounts.paused_tenants()
    now=time.time()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE execution_queue SET status='failed',error='Retry limit reached' WHERE status='running' AND lease_until<=? AND attempts>=3",(now,))
        row=db.execute(f"""SELECT * FROM execution_queue WHERE attempts<3 AND tenant_id NOT IN (SELECT tenant_id FROM tenant_stop) AND tenant_id NOT IN {ended} AND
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
        from .ai_plans import use_tenant, _tenant
        from .email_delivery import current_run
        scope=current_tenant.set(row["tenant_id"])
        model_scope=use_tenant(row["tenant_id"])
        run_scope=current_run.set(_run_context(row))
        try:
            result=_require_output(registry.execute_step(resolve_task(body,row["step"],previous),row["step"]))
        finally:
            current_tenant.reset(scope)
            _tenant.reset(model_scope)
            current_run.reset(run_scope)
        results=previous+[result]
        encoded=json.dumps(results)
        if len(encoded)>2_000_000:
            raise ValueError("Result limit exceeded")
        step=row["step"]+1
        status="succeeded" if step==len(body["steps"]) else "queued"
        with connection() as db:
            updated=db.execute("UPDATE execution_queue SET status=?,step=?,results=?,attempts=0,available_at=?,lease_until=NULL,lease_token=NULL,error=NULL,finished_at=? WHERE id=? AND lease_token=? AND status='running'",(status,step,encoded,time.time(),int(time.time()*1000) if status=="succeeded" else None,row["id"],row["lease_token"]))
            if status=="succeeded" and updated.rowcount:
                _notify_finished(db,row,"succeeded")
    except Exception as exc:
        status="failed" if row["attempts"]>=3 else "queued"
        error=_error_message(exc)
        with connection() as db:
            updated=db.execute("UPDATE execution_queue SET status=?,available_at=?,lease_until=NULL,lease_token=NULL,error=?,finished_at=? WHERE id=? AND lease_token=?",(status,time.time()+min(60,2**row["attempts"]),error,int(time.time()*1000) if status=="failed" else None,row["id"],row["lease_token"]))
            if status=="failed" and updated.rowcount:
                _notify_finished(db,row,"failed",error)
    return True

def _run_context(row):
    """Who approved this run and what the task asked for (emails are sent on their behalf, once per run)."""
    try:
        with connection() as db:
            job=db.execute("SELECT j.description,j.created_by,p.reviewed_by FROM plans p JOIN jobs j ON j.id=p.job_id WHERE p.id=?",(row["plan_id"],)).fetchone()
    except Exception:
        job=None
    return {"run":row["id"],"uid":(job["reviewed_by"] or job["created_by"]) if job else None,"job":job["description"] if job else None}

def _error_message(exc):
    """A short, safe reason for the run log (no stack traces or internal details)."""
    import socket
    if isinstance(exc,(TimeoutError,socket.timeout)) or "timed out" in str(exc).lower():
        return "The AI model did not answer in time. The run will be retried; a premium model is faster."
    if isinstance(exc,(ValueError,KeyError,TypeError)) and str(exc) and len(str(exc))<200 and "Traceback" not in str(exc):
        return "Capability execution failed: "+str(exc).strip("'")
    if isinstance(exc,(ConnectionError,OSError)):
        return "The AI model could not be reached. The run will be retried."
    return "Capability execution failed"

def _notify_finished(db,row,status,error=None):
    """Tell the organization a task finished; scheduled runs say which schedule ran."""
    from . import notifications
    try:
        job=db.execute("SELECT j.id,j.description,j.source FROM plans p JOIN jobs j ON j.id=p.job_id WHERE p.id=?",(row["plan_id"],)).fetchone()
        if not job or job["source"]!="tasks":
            return
        title=("Task finished: " if status=="succeeded" else "Task failed: ")+job["description"][:80]
        body="Open the task to see the result." if status=="succeeded" else (error or "The run failed.")
        notifications.notify(db,row["tenant_id"],"success" if status=="succeeded" else "failure",title,body,"/tasks?task="+job["id"])
    except Exception:
        logging.getLogger("aadhi.runtime").exception("Could not record the task notification")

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
