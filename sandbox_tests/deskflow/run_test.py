"""Drive Aadhi's public API end to end against the DeskFlow helpdesk, using the local model only."""
import json
import sys
import time

import httpx

A = "http://127.0.0.1:8000"
c = httpx.Client(base_url=A, timeout=600)
out = {}


def call(method, path, **kw):
    r = c.request(method, path, **kw)
    if r.status_code >= 400:
        print("FAIL", method, path, r.status_code, r.text[:500])
        sys.exit(1)
    return r.json() if r.content else None


cred = {"email": f"ops{int(time.time())}@example.in", "password": "Test-pass-12345!"}
t = call("POST", "/api/register", json={**cred, "tenant_name": "Acme IT Ops", "name": "Ops Lead"})["tenant_id"]
tok = call("POST", "/api/login", json=cred)["access_token"]
c.headers["Authorization"] = f"Bearer {tok}"
T = f"/api/tenants/{t}"

# 1. Connect the existing app (Custom MCP server) and discover its tools
con = call("POST", f"{T}/connectors", json={"template": "mcp_custom", "name": "DeskFlow Helpdesk",
                                            "base_url": "http://127.0.0.1:9100/mcp", "auth_type": "bearer", "secret": "deskflow-test-token"})
tested = call("POST", f"{T}/connectors/{con['id']}/test")
print("1. CONNECT:", tested["last_test"]["status"], "-", tested["last_test"]["message"])
print("   tools:", [(x["name"], x["access"], x["enabled"]) for x in tested["tools"]])
for tool in ("create_ticket", "update_ticket"):
    call("PUT", f"{T}/connectors/{con['id']}/tools/{tool}", json={"enabled": True})

# 2. Ops read + analysis by the local model
t0 = time.time()
read = call("POST", f"{T}/agent-actions", json={"agent": "ops", "connector_id": con["id"], "tool": "list_tickets",
            "instruction": "List the open helpdesk tickets and tell me which ones have breached their SLA and what to fix first"})
print(f"\n2. READ + ANALYSE ({time.time()-t0:.0f}s): status={read['status']} records={read.get('source_total')}")
print("   answer:\n" + "\n".join("   | " + l for l in (read.get("answer") or "").splitlines()))

# 3. Ops write: the agent prepares tickets with the local model, waits for approval, then posts them
t0 = time.time()
w = call("POST", f"{T}/agent-actions", json={"agent": "ops", "connector_id": con["id"], "tool": "create_ticket",
         "instruction": "Create 2 incident tickets from last night's monitoring alerts: database server db-02 disk at 92 percent, "
                        "and the SSL certificate of the intranet portal expires in 5 days"})
print(f"\n3. WRITE PREPARED ({time.time()-t0:.0f}s): status={w['status']} generated_by={w['generated_by']}")
for rec in w["records"]:
    print("   ", json.dumps(rec))
appr = call("POST", f"{T}/approvals/action/{w['id']}", json={"approve": True})
print("   approved ->", appr.get("status") if isinstance(appr, dict) else appr)
for _ in range(60):
    w2 = call("GET", f"{T}/agent-actions/{w['id']}")
    if w2["status"] not in ("queued", "running", "approved", "awaiting_approval"):
        break
    time.sleep(2)
print("   after worker:", w2["status"], [r.get("message") for r in (w2.get("results") or [])])

# 4. Agent Builder: build a scheduled ops agent in plain language and run it
purpose = "Every weekday at 9 am, list the open tickets in our helpdesk system and flag the ones that breached SLA"
bp = call("POST", "/api/agent-builder/design", json={"purpose": purpose})
print(f"\n4. AGENT BUILDER blueprint: template={bp['template']} name={bp['name']} schedule={bp['schedule_label']} preview={bp['preview']}")
ag = call("POST", f"{T}/custom-agents", json={"purpose": purpose})
run = call("POST", f"{T}/custom-agents/{ag['id']}/runs", json={})
for _ in range(60):
    run = call("GET", f"{T}/custom-agents/runs/{run['id']}")
    if run["status"] not in ("running", "queued"):
        break
    time.sleep(2)
print("   run:", run["status"], "-", run.get("summary"))
for item in run.get("items", [])[:1]:
    print("   source:", item.get("source"), "rows:", len(item.get("table") or []))

json.dump({"tenant": t, "connector": con["id"], "read": read, "write": w2, "blueprint": bp, "run": run}, open("/home/user/run/result.json", "w"), indent=1, default=str)
for item in run.get("items", [])[:6]:
    print("   -", item["id"], "|", item["title"], "|", item.get("due_label"), "|", item.get("source"))
adv = next((i for i in run.get("items", []) if i["id"] == "ADVICE"), None)
if adv:
    print("   advice:\n" + "\n".join("   | " + l for l in adv["draft"].splitlines()))

purpose = "Every weekday at 9 am, list the DeskFlow records from our system"
ag = call("POST", f"{T}/custom-agents", json={"purpose": purpose})
run5 = call("POST", f"{T}/custom-agents/{ag['id']}/runs", json={})
for _ in range(60):
    run5 = call("GET", f"{T}/custom-agents/runs/{run5['id']}")
    if run5["status"] not in ("running", "queued"):
        break
    time.sleep(2)
print(f"\n5. CUSTOM AGENT naming the app: template={ag['template']} status={run5['status']} - {run5.get('summary')}")
for item in run5.get("items", [])[:1]:
    print("   source:", item.get("source"), "rows:", len(item.get("table") or []))
purpose = "Every weekday at 9 am, list the Zendo records from our system"
ag = call("POST", f"{T}/custom-agents", json={"purpose": purpose})
run6 = call("POST", f"{T}/custom-agents/{ag['id']}/runs", json={})
print(f"\n6. CUSTOM AGENT naming an app that is not connected: status={run6['status']} - {run6.get('summary')}")
json.dump({"run4": run, "run5": run5, "run6": run6}, open("/home/user/run/result2.json", "w"), indent=1, default=str)
