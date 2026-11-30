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
            role TEXT NOT NULL CHECK(role IN ('owner','admin','member')),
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
