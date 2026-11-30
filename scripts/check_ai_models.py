"""Explicit operator smoke test; sends only a fixed synthetic prompt."""
import argparse
import json
import time
from statistics import median
from services.core.ai_gateway import available_models, generate

def check(model, *, timeout=90):
    start=time.monotonic()
    try:
        answer=generate([{"role":"user","content":"Reply with the single word READY."}],model=model,timeout=timeout)
        status="passed" if answer.strip().upper()=="READY" else "unexpected_response"
    except Exception:
        status="failed"
    return {"model":model,"status":status,"elapsed_ms":round((time.monotonic()-start)*1000)}

def sample_model(model, *, samples, timeout, max_latency_ms=None, warmup_timeout=None):
    warmup=None
    if warmup_timeout is not None:
        warmup=check(model,timeout=warmup_timeout)
        if warmup["status"]!="passed":
            return {
                "model":model,"status":"failed","samples":samples,"passed_samples":0,
                "median_ms":None,"max_ms":None,"max_latency_ms":max_latency_ms,
                "warmup":warmup,"results":[],
            }
    results=[check(model,timeout=timeout) for _ in range(samples)]
    latencies=[result["elapsed_ms"] for result in results]
    passed=sum(
        result["status"]=="passed" and
        (max_latency_ms is None or result["elapsed_ms"]<=max_latency_ms)
        for result in results
    )
    report={
        "model":model,"status":"passed" if passed==samples else "failed",
        "samples":samples,"passed_samples":passed,
        "median_ms":median(latencies),"max_ms":max(latencies),
        "max_latency_ms":max_latency_ms,"results":results,
    }
    if warmup is not None:
        report["warmup"]=warmup
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",required=True,choices=available_models())
    parser.add_argument("--samples",type=int,choices=range(1,11),default=1)
    parser.add_argument("--timeout-seconds",type=int,default=90,
                        help="HTTP socket timeout for each request (1–90 seconds)")
    parser.add_argument("--warmup-timeout-seconds",type=int,
                        help="Run a separate warm-up request with a 1–180 second HTTP socket timeout")
    parser.add_argument("--max-latency-ms",type=int,
                        help="Fail the probe if any sample exceeds this latency")
    args=parser.parse_args()
    if not 1<=args.timeout_seconds<=90:
        parser.error("--timeout-seconds must be between 1 and 90")
    if args.max_latency_ms is not None and args.max_latency_ms<1:
        parser.error("--max-latency-ms must be positive")
    if args.warmup_timeout_seconds is not None and not 1<=args.warmup_timeout_seconds<=180:
        parser.error("--warmup-timeout-seconds must be between 1 and 180")
    if args.samples==1 and args.max_latency_ms is None and args.warmup_timeout_seconds is None:
        report=check(args.model,timeout=args.timeout_seconds)
    else:
        report=sample_model(args.model,samples=args.samples,timeout=args.timeout_seconds,
                            max_latency_ms=args.max_latency_ms,
                            warmup_timeout=args.warmup_timeout_seconds)
    print(json.dumps(report))
    return 0 if report["status"]=="passed" else 1

if __name__=="__main__":
    raise SystemExit(main())
