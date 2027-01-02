r"""Tasks & schedules: one view of every task, its plan, its runs and its schedules.

A task is a job created on the Tasks page. Its status is worked out from what happened to it,
so a task never looks stuck as a "draft" once it has a plan, a run or a schedule:

  draft -> needs approval (plan waiting) -> approved -> queued/running -> succeeded/failed
                                                      \-> scheduled (recurring)
Archived tasks are hidden from the list (status "cancelled" on the job).
"""
import json

from . import scheduling
from .identity import require_membership
from .storage import connection


def _plans(db, tenant, job_ids):
    if not job_ids:
        return {}
    marks = ",".join("?" * len(job_ids))
    result = {}
    for row in db.execute(f"SELECT id,job_id,status,body FROM plans WHERE tenant_id=? AND job_id IN ({marks})", (tenant, *job_ids)):
        result.setdefault(row["job_id"], []).append({"id": row["id"], "status": row["status"], "steps": json.loads(row["body"])})
    return result


def _runs(db, tenant, plan_ids):
    if not plan_ids:
        return {}
    marks = ",".join("?" * len(plan_ids))
    result = {}
    for row in db.execute(f"""SELECT id,plan_id,status,step,attempts,error,results,enqueued_at,finished_at,available_at
                              FROM execution_queue WHERE tenant_id=? AND plan_id IN ({marks})""", (tenant, *plan_ids)):
        result[row["plan_id"]] = dict(row)
    return result


def _schedules(db, tenant, plan_ids):
    if not plan_ids:
        return []
    marks = ",".join("?" * len(plan_ids))
    rows = [dict(r) for r in db.execute(f"""SELECT s.*,CASE WHEN p.schedule_id IS NULL THEN 0 ELSE 1 END AS paused
                                            FROM schedules s LEFT JOIN paused_schedules p ON p.schedule_id=s.id
                                            WHERE s.tenant_id=? AND s.plan_id IN ({marks})""", (tenant, *plan_ids))]
    for row in rows:
        cadence = scheduling._cadence_of(row)
        row["cadence"] = cadence
        row["description"] = scheduling.describe(cadence)
    return rows


def _status(plans, runs, schedules):
    if schedules and any(not s["paused"] for s in schedules):
        latest = max(runs, key=lambda r: r.get("enqueued_at") or r.get("available_at") or 0) if runs else None
        if latest and latest["status"] in ("queued", "running"):
            return latest["status"]
        return "scheduled"
    if runs:
        latest = max(runs, key=lambda r: r.get("enqueued_at") or r.get("available_at") or 0)
        return latest["status"]
    if any(p["status"] == "approved" for p in plans):
        return "approved"
    if any(p["status"] == "requires_review" for p in plans):
        return "requires_review"
    if plans and all(p["status"] == "rejected" for p in plans):
        return "rejected"
    return "draft"


def _summary(run):
    """A one-line description of a run's result for lists."""
    if not run:
        return None
    if run["status"] == "failed":
        return run.get("error") or "Failed"
    results = json.loads(run["results"]) if isinstance(run.get("results"), str) else (run.get("results") or [])
    if not results:
        return None
    last = results[-1]
    if isinstance(last, dict):
        text = last.get("output") or last.get("analysis")
        if isinstance(text, str):
            first = next((line.strip("#*- ").strip() for line in text.splitlines() if line.strip("#*- ").strip()), "")
            return first[:160]
        if last.get("scope") == "linear_trend_baseline":
            return "Forecast: " + ", ".join(f"{v:,.1f}" for v in last.get("forecast", [])[:6])
        if last.get("scope") == "descriptive_statistics":
            return f"{last['count']} values · mean {last['mean']:,.2f} · min {last['min']:,} · max {last['max']:,}"
        if "count" in last:
            return f"{last['count']} records processed"
    return None


def overview(uid, tenant, include_archived=False, limit=60):
    with connection() as db:
        require_membership(db, uid, tenant)
        query = "SELECT id,description,status,created_at FROM jobs WHERE tenant_id=? AND source='tasks'"
        if not include_archived:
            query += " AND status<>'cancelled'"
        jobs = [dict(r) for r in db.execute(query + " ORDER BY created_at DESC,id LIMIT ?", (tenant, limit))]
        plans = _plans(db, tenant, [j["id"] for j in jobs])
        plan_ids = [p["id"] for items in plans.values() for p in items]
        runs = _runs(db, tenant, plan_ids)
        schedules = _schedules(db, tenant, plan_ids)
    items = []
    for job in jobs:
        job_plans = plans.get(job["id"], [])
        ids = {p["id"] for p in job_plans}
        job_runs = [runs[i] for i in ids if i in runs]
        job_schedules = [s for s in schedules if s["plan_id"] in ids]
        latest = max(job_runs, key=lambda r: r.get("enqueued_at") or r.get("available_at") or 0) if job_runs else None
        agents = []
        for plan in job_plans[-1:]:
            agents = [str(s.get("agent_id")) for s in plan["steps"]]
        items.append({
            "id": job["id"], "description": job["description"], "created_at": job["created_at"],
            "archived": job["status"] == "cancelled",
            "status": _status(job_plans, job_runs, job_schedules), "agents": agents,
            "plan_count": len(job_plans), "run_count": len(job_runs),
            "latest_run": {"id": latest["id"], "status": latest["status"], "finished_at": latest.get("finished_at"),
                           "summary": _summary(latest)} if latest else None,
            "schedules": [{"id": s["id"], "description": s["description"], "paused": bool(s["paused"]), "next_at": s["next_at"]} for s in job_schedules],
        })
    return items


def detail(uid, tenant, job_id):
    with connection() as db:
        require_membership(db, uid, tenant)
        job = db.execute("SELECT id,description,status,created_at,source FROM jobs WHERE tenant_id=? AND id=?", (tenant, job_id)).fetchone()
        if not job:
            raise LookupError("Task not found")
        plans = _plans(db, tenant, [job_id]).get(job_id, [])
        ids = [p["id"] for p in plans]
        runs = _runs(db, tenant, ids)
        schedules = _schedules(db, tenant, ids)
    run_list = []
    for plan in plans:
        run = runs.get(plan["id"])
        if run:
            run_list.append({**{k: run[k] for k in ("id", "plan_id", "status", "step", "attempts", "error", "enqueued_at", "finished_at")},
                             "results": json.loads(run["results"]), "steps": plan["steps"], "summary": _summary(run)})
    run_list.sort(key=lambda r: r.get("enqueued_at") or 0, reverse=True)
    # The plan to act on: the latest that is waiting or approved and not yet run.
    run_plans = {r["plan_id"] for r in run_list}
    scheduled_plans = {s["plan_id"] for s in schedules}
    open_plan = next((p for p in reversed(plans) if p["status"] == "requires_review"), None) or \
        next((p for p in reversed(plans) if p["status"] == "approved" and p["id"] not in run_plans), None)
    source_plan = next((p for p in reversed(plans) if p["id"] in scheduled_plans), None) or \
        next((p for p in reversed(plans) if p["status"] == "approved"), None)
    return {
        "id": job["id"], "description": job["description"], "created_at": job["created_at"], "archived": job["status"] == "cancelled",
        "status": _status(plans, list(runs.values()), schedules),
        "plans": plans, "open_plan": open_plan, "approved_plan": source_plan,
        "runs": run_list[:20],
        "schedules": [{"id": s["id"], "plan_id": s["plan_id"], "description": s["description"], "cadence": s["cadence"], "paused": bool(s["paused"]),
                       "next_at": s["next_at"], "last_run_at": s.get("last_run_at"), "run_count": s.get("run_count") or 0} for s in schedules],
    }


def rerun(uid, tenant, job_id):
    """Run an approved task again (a fresh copy of the approved plan)."""
    item = detail(uid, tenant, job_id)
    plan = item["approved_plan"]
    if not plan:
        raise ValueError("Approve the task's plan first")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        rid = scheduling.spawn(db, tenant, plan["id"], uid)
    return {"id": rid, "status": "queued"}


def archive(uid, tenant, job_id, archived=True):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        role = require_membership(db, uid, tenant)
        row = db.execute("SELECT created_by FROM jobs WHERE tenant_id=? AND id=? AND source='tasks'", (tenant, job_id)).fetchone()
        if not row:
            raise LookupError("Task not found")
        if role not in ("owner", "admin") and row["created_by"] != uid:
            raise PermissionError("Only the task's author or an administrator can archive it")
        db.execute("UPDATE jobs SET status=? WHERE tenant_id=? AND id=?", ("cancelled" if archived else "draft", tenant, job_id))
        if archived:
            # Archiving a task stops its schedules.
            for s in db.execute("""SELECT s.id FROM schedules s JOIN plans p ON p.id=s.plan_id WHERE s.tenant_id=? AND p.job_id=?""", (tenant, job_id)).fetchall():
                db.execute("INSERT INTO paused_schedules(schedule_id) VALUES (?) ON CONFLICT DO NOTHING", (s["id"],))
    return {"id": job_id, "archived": archived}
