import time
import uuid
import json
import os
from datetime import datetime, timedelta, timezone
from .storage import connection
from .identity import require_membership
from .runtime import factory

def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,plan_id TEXT NOT NULL,owner TEXT NOT NULL,interval_seconds INTEGER NOT NULL,next_at REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS paused_schedules(
            schedule_id TEXT PRIMARY KEY REFERENCES schedules(id) ON DELETE CASCADE)""")
        db.execute("""CREATE TABLE IF NOT EXISTS events(tenant_id TEXT NOT NULL,event_id TEXT NOT NULL,run_id TEXT NOT NULL,PRIMARY KEY(tenant_id,event_id))""")
        add_columns(db,"schedules",{"cadence":"TEXT","label":"TEXT","last_run_id":"TEXT","last_run_at":"REAL","run_count":"INTEGER NOT NULL DEFAULT 0"})

def add_columns(db,table,columns):
    """Add missing columns (SQLite preview and PostgreSQL)."""
    if os.environ.get("AADHI_DATABASE_URL"):
        existing={r["column_name"] for r in db.execute("SELECT column_name FROM information_schema.columns WHERE table_name=?",(table,))}
    else:
        existing={r[1] for r in db.execute(f"PRAGMA table_info({table})")}
    for name,kind in columns.items():
        if name not in existing:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

# ---------------------------------------------------------------- cadence
# A schedule runs every N seconds ("interval") or at a time of day: daily, on weekdays,
# weekly on a day, or monthly on a date. Times are in the organization's time zone
# (offset in minutes; India by default).

EVERY=("interval","hour","day","weekdays","week","month")
WEEKDAY_NAMES=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]

def normalize_cadence(cadence):
    if not isinstance(cadence,dict):
        raise ValueError("Invalid schedule")
    every=cadence.get("every")
    if every not in EVERY:
        raise ValueError("Choose how often the task runs")
    result={"every":every,"tz_offset_minutes":int(cadence.get("tz_offset_minutes",330))}
    if not -720<=result["tz_offset_minutes"]<=840:
        raise ValueError("Invalid time zone")
    if every=="interval":
        seconds=int(cadence.get("seconds",3600))
        if not 300<=seconds<=2592000:
            raise ValueError("Interval must be 5 minutes to 30 days")
        result["seconds"]=seconds
        return result
    if every=="hour":
        minute=int(cadence.get("minute",0))
        if not 0<=minute<=59:
            raise ValueError("Invalid minute")
        result["minute"]=minute
        return result
    at=str(cadence.get("at","09:00"))
    try:
        hour,minute=(int(x) for x in at.split(":"))
    except ValueError:
        raise ValueError("Time must look like 09:00")
    if not (0<=hour<=23 and 0<=minute<=59):
        raise ValueError("Time must look like 09:00")
    result["at"]=f"{hour:02d}:{minute:02d}"
    if every=="week":
        weekday=int(cadence.get("weekday",0))
        if not 0<=weekday<=6:
            raise ValueError("Invalid weekday")
        result["weekday"]=weekday
    if every=="month":
        day=int(cadence.get("day",1))
        if not 1<=day<=28:
            raise ValueError("Pick a day from 1 to 28")
        result["day"]=day
    return result

def next_time(cadence,after=None):
    """Next run time (epoch seconds) strictly after `after`."""
    after=time.time() if after is None else after
    if cadence["every"]=="interval":
        return after+cadence["seconds"]
    zone=timezone(timedelta(minutes=cadence.get("tz_offset_minutes",330)))
    now=datetime.fromtimestamp(after,zone)
    if cadence["every"]=="hour":
        candidate=now.replace(minute=cadence["minute"],second=0,microsecond=0)
        if candidate.timestamp()<=after:
            candidate+=timedelta(hours=1)
        return candidate.timestamp()
    hour,minute=(int(x) for x in cadence["at"].split(":"))
    candidate=now.replace(hour=hour,minute=minute,second=0,microsecond=0)
    for _ in range(400):
        ok=candidate.timestamp()>after
        if cadence["every"]=="weekdays":
            ok=ok and candidate.weekday()<5
        elif cadence["every"]=="week":
            ok=ok and candidate.weekday()==cadence["weekday"]
        elif cadence["every"]=="month":
            ok=ok and candidate.day==cadence["day"]
        if ok:
            return candidate.timestamp()
        candidate+=timedelta(days=1)
    raise ValueError("Could not work out the next run")

def describe(cadence):
    every=cadence["every"]
    if every=="interval":
        seconds=cadence["seconds"]
        return f"Every {seconds//3600} hours" if seconds%3600==0 and seconds>=7200 else ("Every hour" if seconds==3600 else f"Every {seconds//60} minutes") if seconds<86400 else (f"Every {seconds//86400} days" if seconds>86400 else "Every day")
    if every=="hour":
        return f"Every hour at :{cadence['minute']:02d}"
    hour,minute=(int(x) for x in cadence["at"].split(":"))
    clock=datetime(2000,1,1,hour,minute).strftime("%I:%M %p").lstrip("0")
    zone=" IST" if cadence.get("tz_offset_minutes",330)==330 else ""
    if every=="day":
        return f"Every day at {clock}{zone}"
    if every=="weekdays":
        return f"Weekdays (Mon–Fri) at {clock}{zone}"
    if every=="week":
        return f"Every {WEEKDAY_NAMES[cadence['weekday']]} at {clock}{zone}"
    return f"Monthly on day {cadence['day']} at {clock}{zone}"

def _cadence_of(row):
    keys=row.keys() if hasattr(row,"keys") else row
    raw=row["cadence"] if "cadence" in keys else None
    if raw:
        try:
            return json.loads(raw)
        except ValueError:
            pass
    return {"every":"interval","seconds":row["interval_seconds"]}

APPROX={"hour":3600,"day":86400,"weekdays":86400,"week":604800,"month":2592000}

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

def schedule(uid,tenant,pid,seconds=None,cadence=None,label=None):
    if cadence is None:
        if not isinstance(seconds,int) or not 300<=seconds<=2592000:
            raise ValueError("Interval must be 300 to 2592000 seconds")
        cadence={"every":"interval","seconds":seconds}
    cadence=normalize_cadence(cadence)
    interval=cadence.get("seconds") or APPROX[cadence["every"]]
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        authorized(db,uid,tenant)
        source(db,tenant,pid)
        sid=str(uuid.uuid4())
        first=next_time(cadence)
        db.execute("INSERT INTO schedules(id,tenant_id,plan_id,owner,interval_seconds,next_at,cadence,label) VALUES (?,?,?,?,?,?,?,?)",
                   (sid,tenant,pid,uid,interval,first,json.dumps(cadence),(label or "")[:200] or None))
        return {"id":sid,"next_at":first,"description":describe(cadence)}

def tick():
    from . import accounts
    ended=accounts.paused_tenants()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        now=time.time()
        # Without a trial or plan nothing starts. The next time moves on, so that a new plan does not start a pile of missed runs.
        for r in db.execute(f"SELECT * FROM schedules WHERE next_at<=? AND tenant_id IN {ended} ORDER BY next_at,id LIMIT 200",(now,)).fetchall():
            db.execute("UPDATE schedules SET next_at=? WHERE id=?",(next_time(_cadence_of(r),now),r["id"]))
        rows=db.execute(f"SELECT * FROM schedules WHERE next_at<=? AND tenant_id NOT IN {ended} AND NOT EXISTS (SELECT 1 FROM paused_schedules p WHERE p.schedule_id=schedules.id) AND tenant_id NOT IN (SELECT tenant_id FROM tenant_stop) ORDER BY next_at, id LIMIT 20",(now,)).fetchall()
        for r in rows:
            try:
                rid=spawn(db,r["tenant_id"],r["plan_id"],r["owner"])
            except (PermissionError,ValueError):
                db.execute("DELETE FROM schedules WHERE id=?",(r["id"],))
                try:
                    from . import notifications
                    notifications.notify(db,r["tenant_id"],"failure","A schedule was removed",
                        "Its plan is no longer approved or its owner lost administrator access. Create the schedule again from Tasks.","/tasks")
                except Exception:
                    pass
            else:
                cadence=_cadence_of(r)
                db.execute("UPDATE schedules SET next_at=?,last_run_id=?,last_run_at=?,run_count=COALESCE(run_count,0)+1 WHERE id=?",
                           (next_time(cadence,now),rid,now,r["id"]))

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
        rows=[dict(r) for r in db.execute("""SELECT s.id,s.plan_id,s.interval_seconds,s.next_at,s.cadence,s.label,s.last_run_id,s.last_run_at,s.run_count,
            CASE WHEN p.schedule_id IS NULL THEN 0 ELSE 1 END AS paused,
            j.id AS job_id,j.description AS job_description,
            (SELECT q.status FROM execution_queue q WHERE q.id=s.last_run_id) AS last_status
            FROM schedules s LEFT JOIN paused_schedules p ON p.schedule_id=s.id
            LEFT JOIN plans pl ON pl.id=s.plan_id LEFT JOIN jobs j ON j.id=pl.job_id
            WHERE s.tenant_id=? ORDER BY paused,s.next_at,s.id LIMIT 100""",(tenant,))]
    for row in rows:
        cadence=_cadence_of(row)
        row["cadence"]=cadence
        row["description"]=describe(cadence)
    return rows

def set_paused(uid,tenant,sid,paused):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        row=db.execute("SELECT owner,plan_id,interval_seconds FROM schedules WHERE tenant_id=? AND id=?",(tenant,sid)).fetchone()
        if not row:
            raise LookupError("Schedule not found")
        if paused:
            db.execute("INSERT INTO paused_schedules(schedule_id) VALUES (?) ON CONFLICT DO NOTHING",(sid,))
        else:
            authorized(db,row["owner"],tenant)
            source(db,tenant,row["plan_id"])
            result=db.execute("DELETE FROM paused_schedules WHERE schedule_id=?",(sid,))
            if result.rowcount:
                full=db.execute("SELECT * FROM schedules WHERE tenant_id=? AND id=?",(tenant,sid)).fetchone()
                db.execute("UPDATE schedules SET next_at=? WHERE tenant_id=? AND id=?",
                           (next_time(_cadence_of(full)),tenant,sid))
        return {"id":sid,"paused":paused}

def remove_schedule(uid,tenant,sid):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        result=db.execute("DELETE FROM schedules WHERE tenant_id=? AND id=?",(tenant,sid))
        return {"removed":result.rowcount==1}


def run_now(uid,tenant,sid):
    """Start a scheduled task immediately (the regular schedule is unchanged)."""
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT plan_id FROM schedules WHERE tenant_id=? AND id=?",(tenant,sid)).fetchone()
        if not row:
            raise LookupError("Schedule not found")
        rid=spawn(db,tenant,row["plan_id"],uid)
        db.execute("UPDATE schedules SET last_run_id=?,last_run_at=?,run_count=COALESCE(run_count,0)+1 WHERE id=?",(rid,time.time(),sid))
        return {"id":rid}
