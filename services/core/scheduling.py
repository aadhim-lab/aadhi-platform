import time
import uuid
import json
from .storage import connection
from .identity import require_membership
from .runtime import factory

def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,plan_id TEXT NOT NULL,owner TEXT NOT NULL,interval_seconds INTEGER NOT NULL,next_at REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS events(tenant_id TEXT NOT NULL,event_id TEXT NOT NULL,run_id TEXT NOT NULL,PRIMARY KEY(tenant_id,event_id))""")

def authorized(db,uid,tenant):
    if require_membership(db,uid,tenant) not in ("owner","admin"):
        raise PermissionError("Administrator required")
    if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
        raise PermissionError("Tenant stopped")

def source(db,tenant,pid):
    row=db.execute("SELECT * FROM plans WHERE tenant_id=? AND id=? AND status='approved'",(tenant,pid)).fetchone()
    if not row or factory().prepare({"status":"approved","steps":json.loads(row["body"])})["status"]!="ready":
        raise ValueError("Approved executable plan required")
    return row

def spawn(db,tenant,pid,uid):
    authorized(db,uid,tenant)
    row=source(db,tenant,pid)
    clone,rid=str(uuid.uuid4()),str(uuid.uuid4())
    db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status,reviewed_by) VALUES (?,?,?,?,?,?)",(clone,row["job_id"],tenant,row["body"],"approved",row["reviewed_by"]))
    db.execute("INSERT INTO execution_queue(id,plan_id,tenant_id,body,available_at) VALUES (?,?,?,?,?)",(rid,clone,tenant,json.dumps({"status":"approved","steps":json.loads(row["body"])}),time.time()))
    return rid

def schedule(uid,tenant,pid,seconds):
    if not 300<=seconds<=2592000:
        raise ValueError("Interval must be 300 to 2592000 seconds")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        authorized(db,uid,tenant)
        source(db,tenant,pid)
        sid=str(uuid.uuid4())
        db.execute("INSERT INTO schedules VALUES (?,?,?,?,?,?)",(sid,tenant,pid,uid,seconds,time.time()+seconds))
        return {"id":sid}

def tick():
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        now=time.time()
        rows=db.execute("SELECT * FROM schedules WHERE next_at<=? AND tenant_id NOT IN (SELECT tenant_id FROM tenant_stop) ORDER BY next_at, id LIMIT 20",(now,)).fetchall()
        for r in rows:
            try:
                spawn(db,r["tenant_id"],r["plan_id"],r["owner"])
            except (PermissionError,ValueError):
                db.execute("DELETE FROM schedules WHERE id=?",(r["id"],))
            else:
                db.execute("UPDATE schedules SET next_at=? WHERE id=?",(now+r["interval_seconds"],r["id"]))

def event(uid,tenant,pid,event_id):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        authorized(db,uid,tenant)
        old=db.execute("SELECT run_id FROM events WHERE tenant_id=? AND event_id=?",(tenant,event_id)).fetchone()
        if old:
            return {"id":old["run_id"]}
        rid=spawn(db,tenant,pid,uid)
        db.execute("INSERT INTO events VALUES (?,?,?)",(tenant,event_id,rid))
        return {"id":rid}

def list_schedules(uid,tenant):
    with connection() as db:
        require_membership(db,uid,tenant)
        return [dict(r) for r in db.execute("SELECT id,plan_id,interval_seconds,next_at FROM schedules WHERE tenant_id=? ORDER BY next_at LIMIT 100",(tenant,))]

def remove_schedule(uid,tenant,sid):
    with connection() as db:
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        result=db.execute("DELETE FROM schedules WHERE tenant_id=? AND id=?",(tenant,sid))
        return {"removed":result.rowcount==1}
