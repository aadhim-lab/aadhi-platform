import os
import time
from .storage import connection
from .identity import require_membership

def summary(uid,tenant):
    with connection() as db:
        require_membership(db,uid,tenant)
        runs={r["status"]:r["total"] for r in db.execute("SELECT status,COUNT(*) AS total FROM execution_queue WHERE tenant_id=? GROUP BY status",(tenant,))}
        attention_runs=[dict(row) for row in db.execute(
            """SELECT q.id,q.status,q.step,j.description
               FROM execution_queue q JOIN plans p ON q.plan_id=p.id AND q.tenant_id=p.tenant_id
               JOIN jobs j ON p.job_id=j.id AND p.tenant_id=j.tenant_id
               WHERE q.tenant_id=? AND q.status IN ('failed','running','queued')
               ORDER BY CASE q.status WHEN 'failed' THEN 0 WHEN 'running' THEN 1 ELSE 2 END,
                        q.available_at DESC,q.id LIMIT 5""",(tenant,)
        )]
        recent_runs=[dict(row) for row in db.execute(
            """SELECT q.id,q.status,q.step,j.description
               FROM execution_queue q JOIN plans p ON q.plan_id=p.id AND q.tenant_id=p.tenant_id
               JOIN jobs j ON p.job_id=j.id AND p.tenant_id=j.tenant_id
               WHERE q.tenant_id=? ORDER BY q.available_at DESC,q.id LIMIT 5""",(tenant,)
        )]
        counts={}
        for table in ("jobs","plans","schedules","artifacts","browser_sessions"):
            counts[table]=db.execute("SELECT COUNT(*) AS total FROM "+table+" WHERE tenant_id=?",(tenant,)).fetchone()["total"]
        stopped=bool(db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone())
        upcoming=[dict(row) for row in db.execute(
            """SELECT next_at,interval_seconds FROM schedules WHERE tenant_id=?
               AND NOT EXISTS (SELECT 1 FROM paused_schedules p WHERE p.schedule_id=schedules.id)
               ORDER BY next_at,id LIMIT 3""",(tenant,)
        )]
        pending_approval_count=db.execute(
            "SELECT COUNT(*) AS total FROM plans WHERE tenant_id=? AND status='requires_review'",(tenant,)
        ).fetchone()["total"]
        pending_approvals=[dict(row) for row in db.execute(
            """SELECT p.id,p.job_id,j.description FROM plans p
               JOIN jobs j ON j.id=p.job_id AND j.tenant_id=p.tenant_id
               WHERE p.tenant_id=? AND p.status='requires_review'
               ORDER BY j.created_at DESC,p.id LIMIT 5""",(tenant,)
        )]
        day=int(time.time()//86400)
        limit=int(os.environ.get("AADHI_ASSISTANT_DAILY_LIMIT","100"))
        if not 1<=limit<=100000:
            raise RuntimeError("Invalid assistant quota configuration")
        usage=db.execute("SELECT requests FROM assistant_usage WHERE tenant_id=? AND day=?",(tenant,day)).fetchone()
        used=usage["requests"] if usage else 0
        assistant_usage={"used":used,"limit":limit,"remaining":max(0,limit-used),"reset_at":(day+1)*86400}
        succeeded=runs.get("succeeded",0)
        outcomes={"succeeded":succeeded,"decided":succeeded+runs.get("failed",0)}
        from .agent_builder import tower_summary
        built_agents=tower_summary(db,tenant)
        return {"built_agents":built_agents,"execution_outcomes":outcomes,"assistant_usage":assistant_usage,"counts":counts,"runs":runs,"attention_runs":attention_runs,"recent_runs":recent_runs,"automation_stopped":stopped,"upcoming_schedules":upcoming,"pending_approvals":pending_approvals,"pending_approval_count":pending_approval_count,"scope":"tenant","browser_sessions_include_closed":True}
