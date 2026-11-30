"""Private Compose acceptance with a deterministic Ollama-compatible fixture."""
import json
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import Request, urlopen

TASK = "Review the synthetic AADHI staging request."
ANALYSIS = "Synthetic staging analysis completed."


class ModelFixture(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/api/chat" or request.get("model") != "staging-fixture":
            self.send_error(400, "Unexpected model route")
            return
        prompt = request["messages"][-1]["content"]
        if prompt == TASK:
            content = ANALYSIS
        elif json.loads(prompt)["requirement"] == TASK:
            content = json.dumps({"steps": [{"agent_id": "2", "task": TASK}]})
        else:
            self.send_error(400, "Unexpected fixture task")
            return
        response = json.dumps({"message": {"content": content}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


def request(path, method="GET", body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    endpoint = Request("http://127.0.0.1:8000" + path, data=data, headers=headers, method=method)
    with urlopen(endpoint, timeout=15) as response:
        return None if response.status == 204 else json.load(response)


def smoke():
    credentials = {
        "email": "ci-" + secrets.token_hex(6) + "@example.test",
        "password": secrets.token_urlsafe(24),
    }
    account = request("/api/register", "POST", {**credentials, "tenant_name": "Compose fixture"})
    token = request("/api/login", "POST", credentials)["access_token"]
    base = "/api/tenants/" + account["tenant_id"]
    try:
        job = request(base + "/jobs", "POST", {"description": TASK}, token)
        plan = request(base + "/jobs/" + job["id"] + "/plans", "POST", token=token)
        if plan["status"] != "requires_review":
            raise SystemExit("Generated plan did not require review")
        plan_path = base + "/plans/" + plan["id"]
        request(plan_path + "/review", "POST", {"decision": "approved"}, token)
        run = request(plan_path + "/execute", "POST", token=token)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            rows = request(base + "/runs", token=token)
            status = next(row for row in rows if row["id"] == run["id"])
            if status["status"] == "failed":
                raise SystemExit("Private Compose worker failed the approved task")
            if status["status"] == "succeeded":
                result = json.loads(status["results"])
                if result[0]["analysis"] != ANALYSIS:
                    raise SystemExit("Unexpected model-backed execution result")
                print("Private Compose: sign-in, model planning, approval, worker execution and result verified")
                return
            time.sleep(0.5)
        raise SystemExit("Private Compose worker did not complete the approved task")
    finally:
        request("/api/logout", "POST", token=token)


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        HTTPServer(("0.0.0.0", 11434), ModelFixture).serve_forever()
    else:
        smoke()
