"""Local preview storage. Production PostgreSQL migration remains required."""
import sqlite3
from pathlib import Path
from contextlib import contextmanager
import os

@contextmanager
def connection(path=None):
    if path is None and os.environ.get("AADHI_DATABASE_URL"):
        from .postgres_storage import connect
        with connect(os.environ["AADHI_DATABASE_URL"]) as db:
            yield db
        return
    target = Path(path or os.environ.get("AADHI_DB_PATH", "data/aadhi.db"))
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()

def _tables(db):
    if os.environ.get("AADHI_DATABASE_URL"):
        return {row["table_name"] for row in db.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")}
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

def initialize(path=None):
    with connection(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS tenants (
            id TEXT PRIMARY KEY, name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS memberships (
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            user_id TEXT NOT NULL REFERENCES users(id),
            role TEXT NOT NULL CHECK(role IN ('owner','admin','member','billing','viewer')),
            PRIMARY KEY(tenant_id,user_id)
        );
        CREATE TABLE IF NOT EXISTS team_invitations (
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            email TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at INTEGER NOT NULL,
            PRIMARY KEY(tenant_id,email)
        );
        CREATE TABLE IF NOT EXISTS team_audit (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            actor_id TEXT NOT NULL REFERENCES users(id),
            target_email TEXT NOT NULL,
            action TEXT NOT NULL,
            previous_role TEXT,
            new_role TEXT,
            occurred_at BIGINT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS team_audit_tenant_time ON team_audit(tenant_id,occurred_at,id);
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id),
            expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            created_by TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
              CHECK(status IN ('draft','queued','running','succeeded','failed','cancelled')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(tenant_id,created_by) REFERENCES memberships(tenant_id,user_id)
        );
        CREATE TABLE IF NOT EXISTS assistant_usage (
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            day INTEGER NOT NULL,
            requests INTEGER NOT NULL,
            PRIMARY KEY(tenant_id,day)
        );
        CREATE INDEX IF NOT EXISTS jobs_tenant ON jobs(tenant_id,created_at);
        """)
        # Jobs created by product agents (ERP Agent, App Builder, ...) are kept out of the task list.
        columns={row[1] for row in db.execute("PRAGMA table_info(jobs)")} if not os.environ.get("AADHI_DATABASE_URL") else {
            row["column_name"] for row in db.execute("SELECT column_name FROM information_schema.columns WHERE table_name='jobs'")}
        if "source" not in columns:
            db.execute("ALTER TABLE jobs ADD COLUMN source TEXT NOT NULL DEFAULT 'tasks'")
            if "plans" in _tables(db):
                db.execute("""UPDATE jobs SET source='erp' WHERE id IN (SELECT job_id FROM plans
                    WHERE body LIKE '[{"agent_id": "27", "task": "{\\"dataset_id\\"%')""")
                db.execute("""UPDATE jobs SET source='builder' WHERE description LIKE 'Build a web application named %'""")
    _migrate_accounts(path)


def _columns(db, table):
    if os.environ.get("AADHI_DATABASE_URL"):
        return {row["column_name"] for row in db.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name=?", (table,))}
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def _migrate_accounts(path=None):
    """Columns for sliding sessions, email verification, terms acceptance, invitation roles and the
    owner/admin/member/billing/viewer role set. Safe to run on every start."""
    import time
    with connection(path) as db:
        if "issued_at" not in _columns(db, "sessions"):
            db.execute("ALTER TABLE sessions ADD COLUMN issued_at BIGINT")
        users = _columns(db, "users")
        if "email_verified_at" not in users:
            db.execute("ALTER TABLE users ADD COLUMN email_verified_at BIGINT")
            # Accounts created before verification existed keep working.
            db.execute("UPDATE users SET email_verified_at=?", (int(time.time()),))
        if "email_verified_method" not in users:
            db.execute("ALTER TABLE users ADD COLUMN email_verified_method TEXT")
            db.execute("UPDATE users SET email_verified_method='legacy' WHERE email_verified_at IS NOT NULL")
        if "terms_version" not in users:
            db.execute("ALTER TABLE users ADD COLUMN terms_version TEXT")
            db.execute("ALTER TABLE users ADD COLUMN terms_accepted_at BIGINT")
        if "suspended_at" not in users:
            db.execute("ALTER TABLE users ADD COLUMN suspended_at BIGINT")
        if "last_login_at" not in users:
            db.execute("ALTER TABLE users ADD COLUMN last_login_at BIGINT")
        invites = _columns(db, "team_invitations")
        if "role" not in invites:
            db.execute("ALTER TABLE team_invitations ADD COLUMN role TEXT NOT NULL DEFAULT 'member'")
            db.execute("ALTER TABLE team_invitations ADD COLUMN invited_by TEXT")
    roles = "('owner','admin','member','billing','viewer')"
    if os.environ.get("AADHI_DATABASE_URL") and path is None:
        with connection() as db:
            db.execute("ALTER TABLE memberships DROP CONSTRAINT IF EXISTS memberships_role_check")
            db.execute(f"ALTER TABLE memberships ADD CONSTRAINT memberships_role_check CHECK (role IN {roles})")
        return
    target = Path(path or os.environ.get("AADHI_DB_PATH", "data/aadhi.db"))
    db = sqlite3.connect(target, timeout=15)
    try:
        sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='memberships'").fetchone()[0]
        if "'viewer'" in sql:
            return
        # SQLite cannot change a CHECK constraint: rebuild the table with foreign keys off.
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("PRAGMA legacy_alter_table=OFF")
        with db:
            db.execute(f"""CREATE TABLE memberships_new (
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                user_id TEXT NOT NULL REFERENCES users(id),
                role TEXT NOT NULL CHECK(role IN {roles}),
                PRIMARY KEY(tenant_id,user_id))""")
            db.execute("INSERT INTO memberships_new SELECT tenant_id,user_id,role FROM memberships")
            db.execute("DROP TABLE memberships")
            db.execute("ALTER TABLE memberships_new RENAME TO memberships")
        db.execute("PRAGMA foreign_keys=ON")
    finally:
        db.close()
