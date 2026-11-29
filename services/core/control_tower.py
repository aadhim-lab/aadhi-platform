from .storage import connection
from .identity import require_membership

def summary(uid,tenant):
    with connection() as db:
        require_membership(db,uid,tenant)
        runs={r["status"]:r["total"] for r in db.execute("SELECT status,COUNT(*) AS total FROM execution_queue WHERE tenant_id=? GROUP BY status",(tenant,))}
        counts={}
        for table in ("jobs","plans","schedules","artifacts","browser_sessions"):
            counts[table]=db.execute("SELECT COUNT(*) AS total FROM "+table+" WHERE tenant_id=?",(tenant,)).fetchone()["total"]
        stopped=bool(db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone())
        return {"counts":counts,"runs":runs,"automation_stopped":stopped,"scope":"tenant","browser_sessions_include_closed":True}
