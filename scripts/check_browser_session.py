"""Trusted operator probe. Never invoke from a customer-facing request."""
import argparse
import json
import subprocess
from pathlib import Path
from services.core.browser_sessions import require_active

ROOT=Path(__file__).resolve().parents[1]

def probe(uid,tenant,sid):
    require_active(uid,tenant,sid)
    result=subprocess.run(["docker","run","--rm","--network","none","--read-only",
        "--cap-drop","ALL","--security-opt","no-new-privileges","--pids-limit","256",
        "--memory","1g","--cpus","2","--user","pwuser","--tmpfs","/tmp:rw,nosuid,size=512m",
        "-v",str(ROOT/"infra/browser/offline_check.py")+":/offline_check.py:ro",
        "aadhi-offline-browser:ci","python","/offline_check.py"],
        capture_output=True,timeout=60,check=False)
    require_active(uid,tenant,sid)
    return {"session_id":sid,"status":"offline_passed" if result.returncode==0 else "offline_failed",
            "navigation_enabled":False,"exit_code":result.returncode}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("user-id","tenant-id","session-id"):
        parser.add_argument("--"+name,required=True)
    args=parser.parse_args()
    report=probe(args.user_id,args.tenant_id,args.session_id)
    print(json.dumps(report))
    return int(report["exit_code"]!=0)

if __name__=="__main__":
    raise SystemExit(main())
