"""Keeps following things that are not finished yet, so nobody has to remember them.

- A payout that the bank is still processing is checked until it is paid, reversed or refused.
- Work that has waited a day for approval is mentioned again, once a day for a week.
Called from the worker; every check is safe to repeat.
"""
import json
import logging
import time

from . import connectors, notifications
from .storage import connection

_log = logging.getLogger("aadhi.followups")
DAY = 86400
PAID = {"processed"}
NOT_PAID = {"reversed", "rejected", "cancelled", "failed", "expired"}
GIVE_UP_AFTER = 14 * DAY


def initialize():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS payout_followups (
            payout_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            agent_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            title TEXT NOT NULL,
            connector_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            state TEXT NOT NULL,
            checks INTEGER NOT NULL DEFAULT 0,
            created_at BIGINT NOT NULL,
            next_at BIGINT
        );
        CREATE INDEX IF NOT EXISTS payout_followups_next ON payout_followups(next_at);
        CREATE TABLE IF NOT EXISTS approval_reminders (
            tenant_id TEXT PRIMARY KEY REFERENCES tenants(id),
            reminded_at BIGINT NOT NULL
        )
        """)


def follow_payout(db, *, tenant, agent_id, run_id, item, connector_id, uid, payout_id, state):
    if state in PAID | NOT_PAID or not payout_id.startswith("pout_"):
        return
    now = int(time.time())
    db.execute("""INSERT INTO payout_followups(payout_id,tenant_id,agent_id,run_id,item_id,title,connector_id,user_id,state,created_at,next_at)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(payout_id) DO NOTHING""",
               (payout_id, tenant, agent_id, run_id, item["id"], item["title"][:200], connector_id, uid, state, now, now + 300))


def _payouts(now):
    with connection() as db:
        due = [dict(r) for r in db.execute("""SELECT * FROM payout_followups WHERE next_at IS NOT NULL AND next_at<=?
                                              AND tenant_id NOT IN (SELECT tenant_id FROM tenant_stop) ORDER BY next_at LIMIT 20""", (now,)).fetchall()]
    for row in due:
        state, reason = row["state"], ""
        try:
            result = connectors.call_tool(row["user_id"], row["tenant_id"], row["connector_id"], "get_payout", {"payout_id": row["payout_id"]}, channel="agent")
            data = result.get("structured") or {}
            if not result["is_error"] and data.get("status"):
                state = str(data["status"]).lower()
                details = data.get("status_details") if isinstance(data.get("status_details"), dict) else {}
                reason = str(details.get("description") or data.get("failure_reason") or "")[:200]
        except Exception:  # noqa: BLE001 - asked again at the next check
            _log.info("Payout %s could not be checked", row["payout_id"], exc_info=True)
        final, tired = state in PAID | NOT_PAID, now - row["created_at"] > GIVE_UP_AFTER
        wait = min(6 * 3600, 300 * 2 ** min(row["checks"], 10))
        with connection() as db:
            db.execute("UPDATE payout_followups SET state=?,checks=checks+1,next_at=? WHERE payout_id=?",
                       (state, None if final or tired else now + wait, row["payout_id"]))
            if state != row["state"]:
                _update_run(db, row, state, reason)
            link = "/agent-builder?agent=" + row["agent_id"]
            if state in PAID:
                notifications.notify(db, row["tenant_id"], "success", f"Paid: {row['title']}", f"The bank completed payout {row['payout_id']}.", link)
            elif state in NOT_PAID:
                notifications.notify(db, row["tenant_id"], "failure", f"Payment did not go through: {row['title']}",
                                     f"Payout {row['payout_id']} was {state}. {reason} The bill is offered again on the agent's next run.".replace("  ", " "), link)
            elif tired:
                notifications.notify(db, row["tenant_id"], "failure", f"Payment still open after 14 days: {row['title']}",
                                     f"Payout {row['payout_id']} is still “{state}”. Please check it in RazorpayX.", link)


def _update_run(db, row, state, reason):
    run = db.execute("SELECT proposals FROM custom_agent_runs WHERE id=? AND tenant_id=?", (row["run_id"], row["tenant_id"])).fetchone()
    if run:
        proposals = json.loads(run["proposals"])
        for item in proposals.get("items", []):
            if item["id"] == row["item_id"]:
                item["outcome"] = {**item.get("outcome", {}), "status": f"Payout {state}" + (f": {reason}" if reason else "")}
        db.execute("UPDATE custom_agent_runs SET proposals=? WHERE id=?", (json.dumps(proposals), row["run_id"]))
    db.execute("UPDATE custom_agent_actions SET status=? WHERE run_id=? AND item_id=?",
               ("failed" if state in NOT_PAID else "completed", row["run_id"], row["item_id"]))


def _approvals(now):
    """One reminder a day per organization for work that has waited between one day and a week."""
    from . import accounts
    ended = accounts.paused_tenants()
    waiting = {}
    with connection() as db:
        for sql, low, high in (
                ("SELECT tenant_id,COUNT(*) AS n FROM agent_actions WHERE status='awaiting_approval' AND tenant_id NOT IN " + ended + " AND created_at BETWEEN ? AND ? GROUP BY tenant_id",
                 (now - 7 * DAY) * 1000, (now - DAY) * 1000),
                ("SELECT tenant_id,COUNT(*) AS n FROM custom_agent_runs WHERE status='awaiting_approval' AND tenant_id NOT IN " + ended + " AND created_at BETWEEN ? AND ? GROUP BY tenant_id",
                 now - 7 * DAY, now - DAY)):
            for row in db.execute(sql, (low, high)).fetchall():
                waiting[row["tenant_id"]] = waiting.get(row["tenant_id"], 0) + row["n"]
        for tenant, count in waiting.items():
            last = db.execute("SELECT reminded_at FROM approval_reminders WHERE tenant_id=?", (tenant,)).fetchone()
            if last and now - last["reminded_at"] < DAY:
                continue
            db.execute("""INSERT INTO approval_reminders(tenant_id,reminded_at) VALUES (?,?)
                          ON CONFLICT(tenant_id) DO UPDATE SET reminded_at=excluded.reminded_at""", (tenant, now))
            notifications.notify(db, tenant, "approval", f"{count} item{'s' if count != 1 else ''} still wait{'s' if count == 1 else ''} for your approval",
                                 "Your agents cannot finish this work until you approve or reject it.", "/control-tower")


def tick(now=None):
    now = int(now if now is not None else time.time())
    _payouts(now)
    _approvals(now)
