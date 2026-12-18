"""Offline migration into an empty initialized PostgreSQL database.
Stop source writers and target services before running.
"""
import argparse
import os
import sqlite3
from services.core import storage,plans,runtime,scheduling,artifacts,browser_sessions,trading

TABLES=("tenants","users","memberships","team_invitations","team_audit","sessions","jobs","plans","tenant_stop","execution_queue","schedules","paused_schedules","events","artifacts","artifact_revisions","artifact_validations","browser_sessions","browser_execution_reports","assistant_usage","trading_settings","trading_positions","trading_orders","trading_prices")

def migrate(path):
    if not os.environ.get("AADHI_DATABASE_URL"):
        raise ValueError("AADHI_DATABASE_URL required")
    storage.initialize()
    plans.initialize()
    runtime.initialize()
    scheduling.initialize()
    artifacts.initialize()
    browser_sessions.initialize()
    trading.initialize()
    from pathlib import Path
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True) as src:
        src.execute("BEGIN")
        existing={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with storage.connection() as dst:
            dst.execute("BEGIN IMMEDIATE")
            for table in TABLES:
                if dst.execute("SELECT COUNT(*) AS n FROM "+table).fetchone()["n"]:
                    raise ValueError("Target must be empty")
            for table in TABLES:
                if table not in existing:
                    continue
                cursor=src.execute("SELECT * FROM "+table)
                columns=[c[0] for c in cursor.description]
                if any(not c.isidentifier() for c in columns):
                    raise ValueError("Invalid source schema")
                sql="INSERT INTO "+table+" ("+",".join(columns)+") VALUES ("+",".join("?" for _ in columns)+")"
                count=0
                for row in cursor:
                    dst.execute(sql,row)
                    count+=1
                if dst.execute("SELECT COUNT(*) AS n FROM "+table).fetchone()["n"]!=count:
                    raise ValueError("Row count mismatch")
                print(table,count)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("--confirm-offline",action="store_true",required=True)
    args=parser.parse_args()
    migrate(args.source)
