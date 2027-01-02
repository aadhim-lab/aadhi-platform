"""Cross-agent views: one activity feed for Execution Monitoring and the dashboard, and one
approval inbox for the Control Tower, covering every agent (catalogue agents, the ERP Agent,
App Builder, built agents and agents acting in connected systems)."""
import json
import time

from . import agent_actions, agent_builder, plans, social
from .identity import require_membership
from .storage import connection

SOURCE_LABEL = {"tasks": "Tasks & schedules", "erp": "ERP Agent", "builder": "App Builder", "agent": "Agent"}


def _ms(value):
    if value is None:
        return None
    return int(value * 1000) if value < 10_000_000_000 else int(value)


def _step_states(count, done, status):
    states = []
    for i in range(count):
        if i < done:
            states.append("done")
        elif i == done and status == "running":
            states.append("running")
        elif i == done and status in ("failed", "cancelled"):
            states.append(status)
        else:
            states.append("waiting")
    return states


def activity(uid, tenant, names, limit=60):
    items = []
    with connection() as db:
        require_membership(db, uid, tenant)
        stopped = bool(agent_builder._stopped(db, tenant))
        rows = db.execute("""SELECT q.id,q.status,q.step,q.error,q.body,q.available_at,q.enqueued_at,q.finished_at,q.attempts,
                                    j.description,j.source,j.created_at AS job_created
                             FROM execution_queue q JOIN plans p ON p.id=q.plan_id AND p.tenant_id=q.tenant_id
                             JOIN jobs j ON j.id=p.job_id AND j.tenant_id=p.tenant_id
                             WHERE q.tenant_id=? ORDER BY COALESCE(q.enqueued_at,0) DESC, q.available_at DESC LIMIT ?""", (tenant, limit)).fetchall()
        for r in rows:
            steps = json.loads(r["body"]).get("steps", [])
            states = _step_states(len(steps), r["step"], r["status"])
            agents = [names.get(str(s.get("agent_id")), f"Agent {s.get('agent_id')}") for s in steps]
            source = r["source"] if "source" in r.keys() else "tasks"
            title = "ERP operations review" if source == "erp" else r["description"][:140]
            items.append({"kind": "run", "id": r["id"], "title": title, "source": SOURCE_LABEL.get(source, source),
                          "agent": ", ".join(dict.fromkeys(agents)) or "Agent", "status": r["status"],
                          "started_at": _ms(r["enqueued_at"]) or _ms(r["available_at"]), "finished_at": r["finished_at"],
                          "error": r["error"], "steps": [{"label": a, "state": s} for a, s in zip(agents, states)],
                          "detail_url": f"/api/tenants/{tenant}/runs/{r['id']}", "link": "/erp" if source == "erp" else "/tasks"})
        try:
            builds = db.execute("""SELECT b.id,b.status,b.error,b.started,b.base_id,b.change_request,j.description
                                   FROM artifact_builds b JOIN plans p ON p.id=b.plan_id AND p.tenant_id=b.tenant_id
                                   JOIN jobs j ON j.id=p.job_id AND j.tenant_id=p.tenant_id
                                   WHERE b.tenant_id=? ORDER BY b.started DESC LIMIT ?""", (tenant, limit)).fetchall()
        except Exception:
            builds = []
        for b in builds:
            status = b["status"]
            if status == "running" and time.time() - b["started"] > 2700:
                status = "failed"
            labels = ["Blueprint", "Source code", "Checks"] if not b["base_id"] else ["Change request", "Revised source", "Checks"]
            done = 3 if status == "succeeded" else 1
            title = ("Change: " + b["change_request"]) if b["change_request"] else b["description"].replace("Build a web application named ", "Build ")
            items.append({"kind": "build", "id": b["id"], "title": title[:140], "source": "App Builder", "agent": "App Builder",
                          "status": status, "started_at": _ms(b["started"]), "finished_at": None, "error": b["error"],
                          "steps": [{"label": l, "state": s} for l, s in zip(labels, _step_states(3, done, "running" if status == "running" else status))],
                          "detail_url": f"/api/tenants/{tenant}/builds/{b['id']}", "link": "/builder"})
    for run in agent_builder.list_runs(uid, tenant, limit=40):
        status = {"awaiting_approval": "needs_approval", "no_action": "succeeded", "completed": "succeeded", "approved": "succeeded",
                  "rejected": "cancelled", "cancelled": "cancelled"}.get(run["status"], run["status"])
        items.append({"kind": "agent_run", "id": run["id"], "title": run["summary"][:140], "source": "Agent Builder",
                      "agent": run.get("agent_name", "Built agent"), "status": status, "started_at": _ms(run["created_at"]),
                      "finished_at": _ms(run.get("decided_at")), "error": None,
                      "steps": [{"label": "Review data", "state": "done"}, {"label": "Approval", "state": "done" if status == "succeeded" else ("running" if status == "needs_approval" else status)}],
                      "detail_url": f"/api/tenants/{tenant}/custom-agents/runs/{run['id']}", "link": "/agent-builder"})
    for action in agent_actions.list_actions(uid, tenant):
        status = {"awaiting_approval": "needs_approval", "preparing": "running", "queued": "queued", "running": "running", "succeeded": "succeeded",
                  "partial": "failed", "failed": "failed", "rejected": "cancelled"}.get(action["status"], action["status"])
        reading, preparing = action["kind"] == "read", action["status"] == "preparing"
        first = "Read " + action["tool_title"] if reading else "Prepare emails" if action["kind"] == "email" else "Prepare records"
        unprepared = action["status"] == "failed" and not action["records"]
        steps = [{"label": first[:60], "state": "running" if preparing else "failed" if unprepared else "done"}]
        if not reading and not unprepared:
            steps.append({"label": "Allowed from now on" if action["always_allowed"] else "Approval",
                          "state": "waiting" if preparing else "running" if status == "needs_approval" else "cancelled" if status == "cancelled" else "done"})
        if not reading and action["total"] > 50:
            left = action["total"] - action["attempted"]
            steps.append({"label": f"{action['posted']} of {action['total']} saved", "state": "running" if status == "running" else "waiting" if left and status != "failed"
                          else "done" if action["posted"] == action["total"] else "failed"})
        for i, record in enumerate(action["records"] if action["total"] <= 50 and not reading else []):
            result = next((r for r in action["results"] if r["index"] == i), None)
            named = lambda *words: next((str(v) for k, v in record.items() if v and any(w in k.lower() for w in words)), None)  # noqa: B023,E731
            label = named("title", "subject") or named("name") or f"Record {i + 1}"
            steps.append({"label": label[:40], "state": "waiting" if result is None else ("done" if result["ok"] else "failed"),
                          "message": result["message"] if result else None})
        items.append({"kind": "action", "id": action["id"], "title": action["instruction"][:140],
                      "source": f"{action['connector_name']} · {action['tool_title']}", "agent": action["agent_name"],
                      "status": status, "started_at": action["created_at"], "finished_at": action["finished_at"],
                      "error": action["error"] or action["note"], "steps": steps, "posted": action["posted"], "total": action["total"],
                      "detail_url": f"/api/tenants/{tenant}/agent-actions/{action['id']}", "link": "/actions?open=" + action["id"]})
    for request in social.overview(uid, tenant)["requests"]:
        posts = [p for p in request["posts"] if p["status"] != "cancelled"]
        states = {p["status"] for p in posts}
        status = "running" if request["status"] == "writing" else "failed" if request["status"] == "failed" or states & {"failed", "check"} else "needs_approval" if "draft" in states \
            else "queued" if states & {"approved", "publishing"} else "succeeded" if posts else "cancelled"
        step = {"draft": "waiting", "approved": "waiting", "publishing": "running", "published": "done", "failed": "failed", "check": "failed"}
        items.append({"kind": "social", "id": request["id"], "title": request["title"], "source": " and ".join(social.NAMES[n] for n in request["networks"]), "agent": "Social Media Agent", "status": status,
                      "started_at": request["created_at"], "finished_at": max([p["published_at"] or 0 for p in posts], default=0) or None,
                      "error": next((p["error"] for p in posts if p["error"]), None),
                      "steps": [{"label": "Write the posts", "state": "running" if status == "running" else "done"}] +
                               [{"label": social.NAMES[p["network"]], "state": step[p["status"]], "message": p["error"]} for p in posts],
                      "detail_url": f"/api/tenants/{tenant}/social/requests/{request['id']}", "link": "/social?request=" + request["id"]})
    items.sort(key=lambda i: i["started_at"] or 0, reverse=True)
    counts = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"items": items[:limit], "counts": counts, "total": len(items), "automation_stopped": stopped}


def approvals(uid, tenant, names):
    pending = []
    with connection() as db:
        role = require_membership(db, uid, tenant)
        rows = db.execute("""SELECT p.id,p.body,p.job_id,j.description,j.source,j.created_at FROM plans p
                             JOIN jobs j ON j.id=p.job_id AND j.tenant_id=p.tenant_id
                             WHERE p.tenant_id=? AND p.status='requires_review' ORDER BY j.created_at DESC LIMIT 50""", (tenant,)).fetchall()
    for r in rows:
        steps = json.loads(r["body"])
        agents = [names.get(str(s.get("agent_id")), f"Agent {s.get('agent_id')}") for s in steps]
        source = r["source"] if "source" in r.keys() else "tasks"
        title = "ERP operations review" if source == "erp" else r["description"][:160]
        pending.append({"kind": "plan", "id": r["id"], "title": title, "agent": ", ".join(dict.fromkeys(agents)),
                        "source": SOURCE_LABEL.get(source, source), "created_at": r["created_at"],
                        "summary": f"{len(steps)} step plan: " + " → ".join(agents), "link": {"erp": "/erp", "builder": "/builder"}.get(source, "/tasks?task=" + r["job_id"]),
                        "runs_on_approval": source == "tasks"})
    for run in agent_builder.list_runs(uid, tenant, limit=50):
        if run["status"] != "awaiting_approval":
            continue
        acts = [i for i in run["items"] if i.get("recommendation") == "act"]
        pending.append({"kind": "agent_run", "id": run["id"], "title": run["summary"][:160], "agent": run.get("agent_name", "Built agent"),
                        "source": "Agent Builder", "created_at": run["created_at"],
                        "summary": f"{len(acts)} recommended actions", "link": "/agent-builder"})
    for action in agent_actions.list_actions(uid, tenant):
        if action["status"] != "awaiting_approval":
            continue
        pending.append({"kind": "action", "id": action["id"], "title": action["instruction"][:160], "agent": action["agent_name"],
                        "source": f"{action['connector_name']} · {action['tool_title']}", "created_at": action["created_at"],
                        "summary": (f"Send {action['total']} emails via {(action.get('channel') or {}).get('connector', 'email')}" if action.get("kind") == "email"
                                    else f"Post {action['total']} records to {action['connector_name']}"), "records": action["records"][:10], "total": action["total"], "can_always_allow": action["can_always_allow"],
                        "invented": action["invented"], "place": action["connector_name"], "work": action["tool_title"],
                        "link": "/actions?open=" + action["id"]})
    for request in social.waiting(uid, tenant):
        drafts = [p for p in request["posts"] if p["status"] in social.EDITABLE]
        pending.append({"kind": "social", "id": request["id"], "title": request["title"], "agent": "Social Media Agent", "source": " and ".join(social.NAMES[n] for n in request["networks"]), "created_at": request["created_at"],
                        "summary": f"{len(drafts)} post{'s' if len(drafts) != 1 else ''} to check", "link": "/social?request=" + request["id"], "open_to_decide": True})
    return {"items": pending, "can_decide": role in ("owner", "admin")}


def _source_of_plan(tenant, plan_id):
    with connection() as db:
        row = db.execute("SELECT j.source FROM plans p JOIN jobs j ON j.id=p.job_id WHERE p.id=? AND p.tenant_id=?", (plan_id, tenant)).fetchone()
    return row["source"] if row else None


def decide(uid, tenant, kind, item_id, approve, always=False):
    if always and kind != "action":
        raise ValueError("Only work in a connected system can be allowed from now on")
    if kind == "plan":
        result = plans.review(uid, tenant, item_id, "approved" if approve else "rejected")
        if approve and _source_of_plan(tenant, item_id) == "tasks":
            # A task approved from Control Tower runs straight away; its result and notification follow.
            from . import runtime
            try:
                queued = runtime.enqueue(uid, tenant, item_id)
                result = {**(result if isinstance(result, dict) else {}), "execution": queued}
            except (PermissionError, ValueError, LookupError):
                pass
        return result
    if kind == "agent_run":
        run = agent_builder.get_run(uid, tenant, item_id)
        ids = [i["id"] for i in run["items"] if i.get("recommendation") == "act"]
        return agent_builder.decide(uid, tenant, item_id, ids if approve else [], reject=not approve)
    if kind == "action":
        return agent_actions.decide(uid, tenant, item_id, approve, always)
    if kind == "social":
        if approve:
            raise ValueError("Open the posts to see their text and pictures, and approve them there")
        for post in social.get(uid, tenant, item_id)["posts"]:
            if post["status"] in social.EDITABLE:
                social.decide(uid, tenant, post["id"], "discard")
        return social.get(uid, tenant, item_id)
    raise ValueError("Unknown approval type")
