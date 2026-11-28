"""Opt-in PostgreSQL compatibility adapter for the preview SQL dialect.
Serializes queue writers using a transaction advisory lock.
"""
from contextlib import contextmanager
import re
import sqlite3

class Connection:
    def __init__(self, db):
        self.db=db
    def execute(self, sql, params=()):
        if sql.strip().upper()=="BEGIN IMMEDIATE":
            return self.db.execute("SELECT pg_advisory_xact_lock(73194201)")
        sql=sql.replace("?", "%s")
        if sql.startswith("INSERT OR IGNORE INTO "):
            sql=sql.replace("INSERT OR IGNORE INTO ","INSERT INTO ",1)+" ON CONFLICT DO NOTHING"
        if sql.lstrip().upper().startswith("CREATE TABLE"):
            sql=re.sub(r"\bREAL\b","DOUBLE PRECISION",sql)
            sql=sql.replace("DEFAULT CURRENT_TIMESTAMP","DEFAULT (CURRENT_TIMESTAMP::text)")
            sql=sql.replace("expires_at INTEGER","expires_at BIGINT")
        return self.db.execute(sql,params)
    def executescript(self, sql):
        for statement in sql.split(";"):
            if statement.strip():
                self.execute(statement)

@contextmanager
def connect(dsn):
    import psycopg
    from psycopg.rows import dict_row
    try:
        with psycopg.connect(dsn,row_factory=dict_row,connect_timeout=10) as db:
            yield Connection(db)
    except psycopg.IntegrityError as exc:
        raise sqlite3.IntegrityError("Database integrity violation") from exc
