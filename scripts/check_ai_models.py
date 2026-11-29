"""Explicit operator smoke test; sends only a fixed synthetic prompt."""
import argparse
import json
import time
from services.core.ai_gateway import available_models, generate

def check(model):
    start=time.monotonic()
    try:
        answer=generate([{"role":"user","content":"Reply with the single word READY."}],model=model)
        status="passed" if answer.strip().upper()=="READY" else "unexpected_response"
    except Exception:
        status="failed"
    return {"model":model,"status":status,"elapsed_ms":round((time.monotonic()-start)*1000)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",required=True,choices=available_models())
    args=parser.parse_args()
    report=check(args.model)
    print(json.dumps(report))
    return 0 if report["status"]=="passed" else 1

if __name__=="__main__":
    raise SystemExit(main())
