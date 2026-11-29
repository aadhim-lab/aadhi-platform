"""Browser control-plane metadata only; no network navigation or browser process."""
import time
import uuid
from .storage import connection
from .identity import require_membership

TTL = 1800
MAX_SESSIONS = 5

def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS browser_sessions (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
        user_id TEXT NOT NULL REFERENCES users(id), expires_at REAL NOT NULL,
        status TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS browser_execution_reports (
        id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES browser_sessions(id),
        exit_code INTEGER NOT NULL, created_at REAL NOT NULL)""")

def create(uid, tenant):
    now=time.time()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        require_membership(db,uid,tenant)
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        db.execute("UPDATE browser_sessions SET status='expired' WHERE tenant_id=? AND user_id=? AND status='reserved' AND expires_at<=?",(tenant,uid,now))
        count=db.execute("SELECT COUNT(*) AS n FROM browser_sessions WHERE tenant_id=? AND user_id=? AND status='reserved'",(tenant,uid)).fetchone()["n"]
        if count>=MAX_SESSIONS:
            raise ValueError("Browser session limit reached")
        sid=str(uuid.uuid4())
        db.execute("INSERT INTO browser_sessions VALUES (?,?,?,?,?)",(sid,tenant,uid,now+TTL,"reserved"))
    return {"id":sid,"status":"reserved","expires_at":now+TTL,"navigation_enabled":False}

def list_sessions(uid,tenant):
    with connection() as db:
        require_membership(db,uid,tenant)
        rows=db.execute("SELECT id,status,expires_at FROM browser_sessions WHERE tenant_id=? AND user_id=? ORDER BY expires_at DESC LIMIT 100",(tenant,uid))
        now=time.time()
        return [{**dict(row),"status":"expired" if row["status"]=="reserved" and row["expires_at"]<=now else row["status"],"navigation_enabled":False} for row in rows]

def close(uid,tenant,sid):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        require_membership(db,uid,tenant)
        result=db.execute("UPDATE browser_sessions SET status='closed' WHERE id=? AND tenant_id=? AND user_id=? AND status='reserved' AND expires_at>?",(sid,tenant,uid,time.time()))
        return {"closed":result.rowcount==1}

def require_active(uid,tenant,sid):
    with connection() as db:
        require_membership(db,uid,tenant)
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        row=db.execute("SELECT id FROM browser_sessions WHERE id=? AND tenant_id=? AND user_id=? AND status='reserved' AND expires_at>?",(sid,tenant,uid,time.time())).fetchone()
        if not row:
            raise PermissionError("Active browser reservation required")

def record_report(uid,tenant,sid,exit_code):
    if type(exit_code) is not int or not -255<=exit_code<=255:
        raise ValueError("Invalid exit code")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        require_membership(db,uid,tenant)
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        if not db.execute("SELECT id FROM browser_sessions WHERE id=? AND tenant_id=? AND user_id=? AND status='reserved' AND expires_at>?",(sid,tenant,uid,time.time())).fetchone():
            raise PermissionError("Active browser reservation required")
        rid=str(uuid.uuid4())
        db.execute("INSERT INTO browser_execution_reports VALUES (?,?,?,?)",(rid,sid,exit_code,time.time()))
        return rid

def list_reports(uid,tenant,sid):
    with connection() as db:
        require_membership(db,uid,tenant)
        if not db.execute("SELECT id FROM browser_sessions WHERE id=? AND tenant_id=? AND user_id=?",(sid,tenant,uid)).fetchone():
            raise PermissionError("Browser session access denied")
        return [{**dict(row),"status":"offline_passed" if row["exit_code"]==0 else "offline_failed","navigation_enabled":False} for row in db.execute("SELECT id,exit_code,created_at FROM browser_execution_reports WHERE session_id=? ORDER BY created_at DESC LIMIT 100",(sid,))]
