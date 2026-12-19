"""Agent Tower: one governed view of every agent an organization uses.

For each agent it reports readiness, the marketplace package that provides it, plans awaiting
approval, runs by status, the last activity and the last error. Everything comes from the
tenant's own plans and execution queue; nothing is estimated.
"""
import json
from collections import defaultdict

from . import marketplace
from .identity import require_membership
from .storage import connection

STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")


def _agent_ids(body):
    try:
        steps = json.loads(body)
    except ValueError:
        return []
    if isinstance(steps, dict):
        steps = steps.get("steps", [])
    return [str(s.get("agent_id")) for s in steps if isinstance(s, dict) and s.get("agent_id") is not None]


def _task_label(description):
    """Structured agent tasks (e.g. ERP reviews) are stored as JSON; show their question instead."""
    try:
        body = json.loads(description)
        if isinstance(body, dict) and isinstance(body.get("question"), str):
            return body["question"][:160]
    except ValueError:
        pass
    return description[:160]


def overview(uid, tenant, catalogue, ready_ids):
    """catalogue: list of agent dicts; ready_ids: agent ids the runtime can execute today."""
    with connection() as db:
        require_membership(db, uid, tenant)
        plans = db.execute(
            """SELECT p.id, p.status, p.body, j.description, j.created_at,
                      q.status AS run_status, q.available_at, q.error, q.id AS run_id
               FROM plans p JOIN jobs j ON j.id=p.job_id AND j.tenant_id=p.tenant_id
               LEFT JOIN execution_queue q ON q.plan_id=p.id AND q.tenant_id=p.tenant_id
               WHERE p.tenant_id=?""", (tenant,)).fetchall()
        installs = {r["package_id"] for r in db.execute(
            "SELECT package_id FROM marketplace_installs WHERE tenant_id=?", (tenant,))}

    by_id = {str(a["id"]): a for a in catalogue}
    stats = defaultdict(lambda: {"plans": 0, "awaiting_approval": 0, "rejected": 0,
                                 "runs": {s: 0 for s in STATUSES}, "last_activity": None,
                                 "last_task": None, "last_error": None, "last_run_id": None})
    for row in plans:
        for agent_id in set(_agent_ids(row["body"])):
            s = stats[agent_id]
            s["plans"] += 1
            if row["status"] == "requires_review":
                s["awaiting_approval"] += 1
            elif row["status"] == "rejected":
                s["rejected"] += 1
            if row["run_status"] in s["runs"]:
                s["runs"][row["run_status"]] += 1
            when = row["available_at"]
            if when and (s["last_activity"] is None or when > s["last_activity"]):
                s["last_activity"] = when
                s["last_task"] = _task_label(row["description"])
                s["last_run_id"] = row["run_id"]
                s["last_error"] = (row["error"] or "")[:240] or None if row["run_status"] == "failed" else None

    package_for = {}
    for pkg in marketplace.PACKAGES:
        for agent_id in pkg["agent_ids"]:
            package_for[agent_id] = pkg

    shown = set(stats) | set(ready_ids) | {a for p in marketplace.PACKAGES if p["id"] in installs for a in p["agent_ids"]}
    agents = []
    for agent_id in shown:
        meta = by_id.get(agent_id)
        if not meta:
            continue
        s = stats[agent_id]
        pkg = package_for.get(agent_id)
        runs = s["runs"]
        decided = runs["succeeded"] + runs["failed"]
        if runs["running"] or runs["queued"]:
            health = "active"
        elif s["awaiting_approval"]:
            health = "needs_approval"
        elif s["last_error"] and runs["failed"]:
            health = "attention"
        elif agent_id in ready_ids:
            health = "ready"
        else:
            health = "planned"
        agents.append({
            "id": agent_id, "name": meta["name"], "category": meta.get("category", ""),
            "executable": agent_id in ready_ids, "health": health,
            "package": {"id": pkg["id"], "name": pkg["name"], "route": pkg["route"],
                        "installed": pkg["id"] in installs} if pkg else None,
            "plans": s["plans"], "awaiting_approval": s["awaiting_approval"], "rejected": s["rejected"],
            "runs": runs, "success_rate": round(100 * runs["succeeded"] / decided) if decided else None,
            "last_activity": s["last_activity"], "last_task": s["last_task"],
            "last_run_id": s["last_run_id"], "last_error": s["last_error"],
        })
    agents.extend(_built_agents(uid, tenant))
    agents.extend(_action_agents(uid, tenant))
    order = {"attention": 0, "needs_approval": 1, "active": 2, "ready": 3, "paused": 4, "planned": 5}
    agents.sort(key=lambda a: (order[a["health"]], -(a["last_activity"] or 0), int(a["id"]) if a["id"].isdigit() else 10**6))
    totals = {"agents": len(agents), "executable": sum(a["executable"] for a in agents),
              "awaiting_approval": sum(a["awaiting_approval"] for a in agents),
              "running": sum(a["runs"]["running"] + a["runs"]["queued"] for a in agents),
              "failed": sum(a["runs"]["failed"] for a in agents),
              "succeeded": sum(a["runs"]["succeeded"] for a in agents),
              "catalogue": len(catalogue)}
    return {"totals": totals, "agents": agents}


def _built_agents(uid, tenant):
    """Agents the organization built in Agent Builder, in the same row shape."""
    from . import agent_builder
    try:
        built = agent_builder.tower(uid, tenant)["agents"]
    except Exception:
        return []
    rows = []
    for a in built:
        health = ("needs_approval" if a["pending_approvals"] else
                  "paused" if a["status"] == "paused" else "ready")
        rows.append({
            "id": "built:" + a["id"], "name": a["name"], "category": "Built agent · " + a["template"].replace("_", " "),
            "executable": a["status"] == "active", "health": health, "built": True,
            "package": {"id": "agent-builder", "name": a.get("schedule_label") or "Agent Builder", "route": "/agent-builder", "installed": True},
            "plans": a["runs"], "awaiting_approval": a["pending_approvals"], "rejected": 0,
            "runs": {"queued": 0, "running": 0, "succeeded": a["runs"] - a["pending_approvals"], "failed": 0, "cancelled": 0},
            "success_rate": None, "last_activity": a["last_run_at"], "last_task": f"{a['actions']} actions approved",
            "last_run_id": None, "last_error": None,
        })
    return rows


def _action_agents(uid, tenant):
    """Agents working inside connected customer systems (ERP, CRM, ...), one row per agent."""
    from . import agent_actions
    try:
        actions = agent_actions.list_actions(uid, tenant, limit=200)
    except Exception:
        return []
    rows = {}
    for a in actions:
        row = rows.setdefault(a["agent"], {
            "id": "systems:" + a["agent"], "name": a["agent_name"] + " · in your systems", "category": "Connected systems",
            "executable": True, "health": "ready", "built": True,
            "package": {"id": "agent-actions", "name": "Agents in your systems", "route": "/actions", "installed": True},
            "plans": 0, "awaiting_approval": 0, "rejected": 0,
            "runs": {"queued": 0, "running": 0, "succeeded": 0, "failed": 0, "cancelled": 0},
            "success_rate": None, "last_activity": None, "last_task": None, "last_run_id": None, "last_error": None})
        row["plans"] += 1
        status = a["status"]
        if status == "awaiting_approval":
            row["awaiting_approval"] += 1
        elif status == "rejected":
            row["rejected"] += 1
        elif status in ("queued", "running", "succeeded", "failed"):
            row["runs"][status] += 1
        elif status == "partial":
            row["runs"]["failed"] += 1
        seconds = (a["created_at"] or 0) / 1000
        if row["last_activity"] is None or seconds > row["last_activity"]:
            row["last_activity"], row["last_task"] = seconds, a["instruction"][:120]
            row["last_error"] = a["error"] if status in ("failed", "partial") else None
    for row in rows.values():
        runs = row["runs"]
        decided = runs["succeeded"] + runs["failed"]
        row["success_rate"] = round(100 * runs["succeeded"] / decided) if decided else None
        row["health"] = ("active" if runs["running"] or runs["queued"] else "needs_approval" if row["awaiting_approval"]
                         else "attention" if row["last_error"] else "ready")
    return list(rows.values())
