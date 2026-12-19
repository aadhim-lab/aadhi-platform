"""In-app notifications for an organization: approvals needed, runs finished, builds ready."""
import time
import uuid

from .identity import require_membership
from .storage import connection

KINDS = ("approval", "success", "failure", "info")


def initialize():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS notifications (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            link TEXT,
            created_at BIGINT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS notifications_tenant ON notifications(tenant_id, created_at);
        CREATE TABLE IF NOT EXISTS notification_reads (
            tenant_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            read_until BIGINT NOT NULL,
            PRIMARY KEY (tenant_id, user_id)
        )
        """)


def notify(db, tenant, kind, title, body="", link=None):
    """Record a notification inside the caller's transaction."""
    if kind not in KINDS:
        kind = "info"
    db.execute("INSERT INTO notifications(id,tenant_id,kind,title,body,link,created_at) VALUES (?,?,?,?,?,?,?)",
               (str(uuid.uuid4()), tenant, kind, title[:200], body[:1000], link, int(time.time() * 1000)))


def send(tenant, kind, title, body="", link=None):
    with connection() as db:
        notify(db, tenant, kind, title, body, link)


def list_for(uid, tenant, limit=30):
    with connection() as db:
        require_membership(db, uid, tenant)
        row = db.execute("SELECT read_until FROM notification_reads WHERE tenant_id=? AND user_id=?", (tenant, uid)).fetchone()
        read_until = row["read_until"] if row else 0
        items = [dict(r) for r in db.execute(
            "SELECT id,kind,title,body,link,created_at FROM notifications WHERE tenant_id=? ORDER BY created_at DESC,id LIMIT ?",
            (tenant, limit))]
        unread = db.execute("SELECT COUNT(*) AS n FROM notifications WHERE tenant_id=? AND created_at>?", (tenant, read_until)).fetchone()["n"]
    for item in items:
        item["unread"] = item["created_at"] > read_until
    return {"items": items, "unread": unread}


def mark_read(uid, tenant):
    now = int(time.time() * 1000)
    with connection() as db:
        require_membership(db, uid, tenant)
        db.execute("""INSERT INTO notification_reads(tenant_id,user_id,read_until) VALUES (?,?,?)
                      ON CONFLICT(tenant_id,user_id) DO UPDATE SET read_until=excluded.read_until""", (tenant, uid, now))
    return {"unread": 0}
