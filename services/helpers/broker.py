"""Private Hermes and OpenClaw agents for Aadhi customers, one locked container per customer and helper.

Runs on the helper server as a small service that listens on 127.0.0.1 only; Aadhi reaches it through a
restricted SSH tunnel. It is the only thing there that may use Docker, and it can do nothing but the
fixed actions below, for a customer id and a helper name that it checks first:

    GET    /health                                   which helpers this server offers
    PUT    /customers/{id}/{helper}   {"model_key"}  set up and start
    GET    /customers/{id}/{helper}                  "starting", "ready" or "sleeping"; 404 when not set up
    DELETE /customers/{id}/{helper}                  remove the container and everything it kept
    POST   /customers/{id}/{helper}/chat             hand over a task (OpenAI chat format) and wait for the answer

A helper that nobody uses is put to sleep, so the memory limit counts helpers at work, not customers.
Standard library only, so that it runs with the server's own Python.
"""
import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import uuid
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_network
from pathlib import Path

_log = logging.getLogger("aadhi.helpers")
ROUTE = re.compile(r"/customers/([0-9a-f]{24})/(hermes|openclaw)(/chat)?")
MODEL_KEY = re.compile(r"[A-Za-z0-9_.\-]{20,200}")
MAX_BODY = 1_000_000
MAX_ANSWER = 5_000_000
LABEL = "aadhi.helper"


def _hermes_files(model_url, model_key, gateway_key):
    # JSON is valid YAML, and cannot be broken by a value.
    # Only tools that work inside its own folder or read the web: no terminal, no code, no messaging.
    config = {"model": {"provider": "custom", "model": "aadhi-universe", "base_url": model_url, "api_key": model_key, "context_length": 65536},
              "platform_toolsets": {"api_server": ["web", "file", "memory", "todo"]},
              "web": {"search_backend": "ddgs", "extract_backend": "aadhi-pages", "keyless_fallback": False}, "plugins": {"enabled": ["aadhi-pages"]}}
    env = f"API_SERVER_ENABLED=true\nAPI_SERVER_HOST=0.0.0.0\nAPI_SERVER_KEY={gateway_key}\n"
    return {"config.yaml": json.dumps(config, indent=1), ".env": env, "plugins/aadhi-pages/__init__.py": Path(__file__).with_name("hermes_pages.py").read_text(),
            "plugins/aadhi-pages/plugin.yaml": json.dumps({"name": "aadhi-pages", "version": "1.0.0", "description": "Reads public web pages", "kind": "backend",
                                                           "provides_web_providers": ["aadhi-pages"]})}


def _openclaw_files(model_url, model_key, gateway_key):
    config = {
        "gateway": {"mode": "local", "bind": "lan", "port": 18789, "auth": {"mode": "token", "token": gateway_key}, "controlUi": {"enabled": False},
                    "http": {"endpoints": {"chatCompletions": {"enabled": True}}}},
        "agents": {"defaults": {"model": {"primary": "aadhi/aadhi-universe"}, "workspace": "/home/node/.openclaw/workspace", "skipBootstrap": True}},
        "models": {"mode": "merge", "providers": {"aadhi": {"baseUrl": model_url, "apiKey": model_key, "api": "openai-completions", "models": [
            {"id": "aadhi-universe", "name": "Aadhi Universe", "input": ["text"], "contextWindow": 65536, "maxTokens": 8000}]}}},
        "tools": {"profile": "coding", "allow": ["web_fetch", "web_search", "group:fs"], "fs": {"workspaceOnly": True},
                  "deny": ["group:runtime", "group:automation", "group:messaging", "group:nodes", "group:ui", "group:github"]},
    }
    return {"openclaw.json": json.dumps(config, indent=1)}


HELPERS = {
    "hermes": {"image": os.environ.get("AADHI_HERMES_IMAGE", "nousresearch/hermes-agent:latest"), "command": ["gateway", "run"], "port": 8642, "health": "/health",
               "uid": 10000, "memory": "1g", "cpus": "1", "data": "/opt/data", "files": _hermes_files, "model": "hermes-agent",
               "tmpfs": ["/tmp", "/run:uid=10000,gid=10000,mode=755,exec"]},
    "openclaw": {"image": os.environ.get("AADHI_OPENCLAW_IMAGE", "openclaw/openclaw:slim"), "command": [], "port": 18789, "health": "/healthz",
                 "uid": 1000, "memory": "2g", "cpus": "2", "data": "/home/node/.openclaw", "files": _openclaw_files, "model": "openclaw/default",
                 "tmpfs": ["/tmp", "/home/node/.cache:uid=1000,gid=1000"]},
}


class Refused(Exception):
    """An answer for Aadhi: an HTTP status, a code it understands, and a sentence for people."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


def docker(*args, timeout=60, check=True):
    done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    if check and done.returncode:
        raise RuntimeError(f"docker {args[0]}: {done.stderr.strip()[:300]}")
    return done.stdout.strip() if done.returncode == 0 else ""


class Broker:
    def __init__(self, folder, model_url, *, network="10.231.0.0/16", max_running=4, idle_seconds=1800, runtime="", max_data=2 << 30, min_free=5 << 30, start_seconds=200):
        self.folder, self.model_url = Path(folder), model_url
        self.networks = list(ip_network(network).subnets(new_prefix=28))
        self.max_running, self.idle_seconds, self.runtime = max_running, idle_seconds, runtime
        self.max_data, self.min_free, self.start_seconds = max_data, min_free, start_seconds
        self.lock = threading.RLock()  # Docker changes and capacity decisions happen one at a time
        self.busy = defaultdict(int)
        self.used = {}
        self.folder.mkdir(parents=True, exist_ok=True)
        os.chmod(self.folder, 0o711)

    # -------------------------------------------------------- one customer's helper

    def _name(self, customer, helper):
        return f"aadhi-helper-{helper}-{customer}"

    def _home(self, customer, helper):
        return self.folder / self._name(customer, helper)

    def _running(self):
        return set(docker("ps", "--filter", "label=" + LABEL, "--format", "{{.Names}}").split())

    def _set_up(self, customer, helper):
        """Also False when a newer version of this service needs a file that is not there yet: Aadhi then sets it up again."""
        home = self._home(customer, helper)
        return all((home / name).is_file() for name in ("settings.json", *HELPERS[helper]["files"]("", "", "")))

    def put(self, customer, helper, model_key):
        if not MODEL_KEY.fullmatch(model_key or ""):
            raise Refused(400, "invalid", "The model key is missing")
        home, spec = self._home(customer, helper), HELPERS[helper]
        with self.lock:
            # The settings are kept outside the folder that the container can write to, and are mounted read-only.
            # Nothing here ever writes into or follows a link inside that folder.
            data = home / "data"
            if not data.is_dir():
                data.mkdir(parents=True)
                os.chmod(home, 0o711)
                if os.geteuid() == 0:
                    os.chown(data, spec["uid"], spec["uid"])
                os.chmod(data, 0o700)
            settings = home / "settings.json"
            gateway_key = json.loads(settings.read_text())["gateway_key"] if settings.is_file() else secrets.token_hex(32)
            for name, text in spec["files"](self.model_url, model_key, gateway_key).items():
                self._write(home / name, text, spec["uid"])
            self._write(settings, json.dumps({"gateway_key": gateway_key, "model_key": hashlib.sha256(model_key.encode()).hexdigest()}), None)
        threading.Thread(target=self._warm, args=(customer, helper), daemon=True).start()
        return {"state": "starting"}

    def _write(self, path, text, uid):
        """Replaced as a whole, so a container never reads half a file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = path.with_name(path.name + ".new")
        fresh.unlink(missing_ok=True)
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400), "w") as handle:
            handle.write(text)
        if uid is not None and os.geteuid() == 0:
            os.chown(fresh, uid, uid)
        os.replace(fresh, path)

    def _warm(self, customer, helper):
        """Start it ahead of the first task. Not needed for the task to work, so a full server is no error."""
        try:
            self._awake(customer, helper)
        except Exception:
            _log.info("%s was not started ahead of its first task", self._name(customer, helper), exc_info=True)

    def _arguments(self, customer, helper):
        """`docker create` for this helper. Everything a container may do is decided here."""
        name, home, spec = self._name(customer, helper), self._home(customer, helper), HELPERS[helper]
        args = ["--name", name, "--hostname", helper, "--label", LABEL + "=" + helper, "--network", name, "--publish", f"127.0.0.1::{spec['port']}",
                "--user", f"{spec['uid']}:{spec['uid']}", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--memory", spec["memory"], "--memory-swap", spec["memory"], "--cpus", spec["cpus"], "--pids-limit", "256", "--pull", "never",
                "--log-opt", "max-size=5m", "--log-opt", "max-file=2", "--volume", f"{home / 'data'}:{spec['data']}"]
        for path in spec["tmpfs"]:
            args += ["--tmpfs", path + ("," if ":" in path else ":") + "size=256m"]
        for file in spec["files"]("", "", ""):
            args += ["--volume", f"{home / file}:{spec['data']}/{file}:ro"]
        if self.runtime:
            args += ["--runtime", self.runtime]
        return [*args, spec["image"], *spec["command"]]

    def _network(self, name):
        if docker("network", "inspect", name, "--format", "{{.Name}}", check=False):
            return
        ids = docker("network", "ls", "-q").split()
        taken = [ip_network(s) for s in docker("network", "inspect", *ids, "--format", "{{range .IPAM.Config}}{{.Subnet}} {{end}}").split() if ":" not in s] if ids else []
        subnet = next((n for n in self.networks if not any(n.overlaps(t) for t in taken)), None)
        if not subnet:
            raise Refused(503, "busy", "This server has no room for another helper")
        docker("network", "create", "--driver", "bridge", "--subnet", str(subnet), "--label", LABEL, name)

    def _start(self, customer, helper):
        name = self._name(customer, helper)
        with self.lock:
            if not self._set_up(customer, helper):
                raise Refused(404, "not_set_up", "This helper is not turned on")
            running = self._running()
            home = self._home(customer, helper)
            arguments = self._arguments(customer, helper)
            wanted = hashlib.sha256("\n".join([json.dumps(arguments), *((home / f).read_text() for f in HELPERS[helper]["files"]("", "", ""))]).encode()).hexdigest()
            made = docker("inspect", name, "--format", '{{index .Config.Labels "aadhi.spec"}}', check=False)
            if name in running and made == wanted:
                return
            if self.busy[name] > 1 and name in running:
                return  # another task is using it; the new settings apply when it is started again
            if shutil.disk_usage(self.folder).free < self.min_free or self._size(home / "data") > self.max_data:
                raise Refused(507, "full", "This helper has no storage left")
            running.discard(name)
            if len(running) >= self.max_running:
                idle = sorted((n for n in running if not self.busy[n]), key=lambda n: self.used.get(n, 0))
                if not idle:
                    raise Refused(503, "busy", "All helpers are at work. This task waits for its turn.")
                docker("stop", "--time", "10", idle[0])
            if made != wanted:
                if made or docker("inspect", name, "--format", "{{.Id}}", check=False):
                    docker("rm", "--force", name)
                self._network(name)
                docker("create", "--label", "aadhi.spec=" + wanted, *arguments)
            docker("start", name)
            self.used[name] = time.time()

    @staticmethod
    def _size(folder):
        total = 0
        for root, _, files in os.walk(folder):
            for file in files:
                try:
                    total += os.lstat(os.path.join(root, file)).st_size
                except OSError:
                    pass
        return total

    def _port(self, name, helper):
        found = docker("port", name, f"{HELPERS[helper]['port']}/tcp", check=False).splitlines()
        return int(found[0].rsplit(":", 1)[1]) if found else 0

    def _healthy(self, customer, helper):
        port = self._port(self._name(customer, helper), helper)
        if not port:
            return 0
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            link.request("GET", HELPERS[helper]["health"])
            return port if link.getresponse().status == 200 else 0
        except (OSError, http.client.HTTPException):
            return 0
        finally:
            link.close()

    def _awake(self, customer, helper):
        self._start(customer, helper)
        until = time.monotonic() + self.start_seconds
        while time.monotonic() < until:
            port = self._healthy(customer, helper)
            if port:
                return port
            time.sleep(1)
        _log.error("%s did not start: %s", self._name(customer, helper), docker("logs", "--tail", "20", self._name(customer, helper), check=False)[-1500:])
        raise Refused(503, "busy", "The helper is still starting")

    def state(self, customer, helper):
        if not self._set_up(customer, helper):
            raise Refused(404, "not_set_up", "This helper is not turned on")
        if self._name(customer, helper) not in self._running():
            return {"state": "sleeping"}
        return {"state": "ready" if self._healthy(customer, helper) else "starting"}

    def delete(self, customer, helper):
        name, home = self._name(customer, helper), self._home(customer, helper)
        with self.lock:
            (home / "settings.json").unlink(missing_ok=True)
            docker("rm", "--force", name, check=False)
            docker("network", "rm", name, check=False)
            if home.is_dir():
                shutil.rmtree(home)
            self.used.pop(name, None)
        return {"state": "removed"}

    def chat(self, customer, helper, body, timeout):
        name = self._name(customer, helper)
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            raise Refused(400, "invalid", "There is no task")
        with self.lock:
            if self.busy[name] >= 2:
                raise Refused(503, "busy", "This helper already works on two tasks. This one waits for its turn.")
            self.busy[name] += 1
        try:
            port = self._awake(customer, helper)
            key = json.loads((self._home(customer, helper) / "settings.json").read_text())["gateway_key"]
            link = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
            try:
                link.request("POST", "/v1/chat/completions", json.dumps({"model": HELPERS[helper]["model"], "stream": False, "messages": messages}),
                             # A conversation of its own for every task: nothing of an earlier or interrupted one comes along.
                             {"Authorization": "Bearer " + key, "Content-Type": "application/json", "X-Hermes-Session-Id": "aadhi-" + uuid.uuid4().hex})
                answer = link.getresponse()
                data = answer.read(MAX_ANSWER + 1)
            except (OSError, http.client.HTTPException):
                raise Refused(502, "uncertain", "The helper stopped before it answered")
            finally:
                link.close()
            if answer.status >= 400 or len(data) > MAX_ANSWER:
                _log.warning("%s answered HTTP %s: %s", name, answer.status, data[:300])
                raise Refused(502, "failed", f"The helper could not do the task (HTTP {answer.status})")
            return json.loads(data)
        finally:
            with self.lock:
                self.busy[name] -= 1
                self.used[name] = time.time()

    def rest(self):
        """Put helpers to sleep that nobody uses, and any that fill the disk."""
        with self.lock:
            for name in self._running():
                self.used.setdefault(name, time.time())
                idle = not self.busy[name] and time.time() - self.used[name] > self.idle_seconds
                if idle or self._size(self.folder / name / "data") > self.max_data:
                    docker("stop", "--time", "10", name, check=False)


def handler(broker, token, task_seconds=600):
    expected = hashlib.sha256(token.encode()).digest()

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "aadhi-helpers", ""
        timeout = 60

        def log_message(self, *args):
            _log.info("%s %s", self.command, " ".join(map(str, args[1:])))

        def _answer(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _do(self):
            given = self.headers.get("Authorization", "")
            if not hmac.compare_digest(hashlib.sha256(given.removeprefix("Bearer ").encode()).digest(), expected):
                raise Refused(401, "denied", "Wrong token")
            if self.path == "/health" and self.command == "GET":
                return {"helpers": sorted(HELPERS)}
            match = ROUTE.fullmatch(self.path)
            if not match:
                raise Refused(404, "unknown", "Not found")
            customer, helper, chat = match.groups()
            if self.command == "GET" and not chat:
                return broker.state(customer, helper)
            if self.command == "DELETE" and not chat:
                return broker.delete(customer, helper)
            if (self.command == "POST") != bool(chat) or self.command not in ("PUT", "POST"):
                raise Refused(405, "unknown", "Not allowed")
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > MAX_BODY:
                raise Refused(413, "invalid", "The task is too long")
            try:
                body = json.loads(self.rfile.read(int(length)))
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise Refused(400, "invalid", "Send a JSON object")
            return broker.chat(customer, helper, body, task_seconds) if chat else broker.put(customer, helper, body.get("model_key"))

        def _serve(self):
            try:
                status, body = 200, self._do()
            except Refused as exc:
                status, body = exc.status, {"error": str(exc), "code": exc.code}
            except Exception:
                _log.exception("%s failed", self.command)
                status, body = 500, {"error": "The helper server had a problem", "code": "failed"}
            try:
                self._answer(status, body)
            except OSError:
                _log.info("Nobody waited for the answer")

        do_GET = do_PUT = do_POST = do_DELETE = _serve

    return Handler


def _firewalled(network):
    """Containers may reach the internet, never this server or a private network. See deploy/helpers/firewall.sh."""
    return all(subprocess.run(["iptables", "-w", "-C", chain, "-s", network, "-j", "AADHI-HELPERS"], capture_output=True).returncode == 0 for chain in ("INPUT", "DOCKER-USER"))


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    env = os.environ
    token, network = env.get("AADHI_HELPERS_TOKEN", ""), env.get("AADHI_HELPERS_NETWORK", "10.231.0.0/16")
    if len(token) < 32:
        raise SystemExit("AADHI_HELPERS_TOKEN must have at least 32 characters")
    if env.get("AADHI_HELPERS_NO_FIREWALL") != "for-a-local-try" and not _firewalled(network):
        raise SystemExit("The firewall rules are missing. Run deploy/helpers/firewall.sh first.")
    broker = Broker(env.get("AADHI_HELPERS_DIR", "/var/lib/aadhi-helpers"), env.get("AADHI_MODEL_URL", "https://aadhi.online/api/openai/v1").rstrip("/"), network=network,
                    max_running=int(env.get("AADHI_HELPERS_MAX_RUNNING", "4")), idle_seconds=int(env.get("AADHI_HELPERS_IDLE_SECONDS", "1800")), runtime=env.get("AADHI_HELPERS_RUNTIME", ""))

    def rest():
        while True:
            time.sleep(60)
            try:
                broker.rest()
            except Exception:
                _log.exception("Could not look for unused helpers")
    threading.Thread(target=rest, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", int(env.get("AADHI_HELPERS_PORT", "18200"))), handler(broker, token))
    server.daemon_threads = True
    _log.info("Ready on 127.0.0.1:%s", server.server_address[1])
    server.serve_forever()


if __name__ == "__main__":
    main()
