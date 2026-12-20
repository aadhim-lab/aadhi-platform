"""App Builder projects: every app the organization has built, with its versions, the build in
progress and where it is published, so people can come back, change it and push it to GitHub.
"""
import base64
import json
import re
import time

from . import connector_http, connectors, notifications
from .application_factory import APP_TYPES, app_type_of
from .identity import require_membership
from .storage import connection

NAME = re.compile(r'^Build a web application named "(.+?)"\.\s*', re.S)
REPO = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")


def _parse(description):
    match = NAME.match(description or "")
    name = match.group(1) if match else (description or "App")[:60]
    rest = description[match.end():] if match else description
    kind = app_type_of(rest)
    requirement = re.sub(r"\[App type: [a-z_0-9]+\]\s*", "", rest).strip()
    return name, kind, requirement


def list_apps(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        rows = db.execute("""SELECT p.id AS plan_id,p.status AS plan_status,j.id AS job_id,j.description,j.created_at
                             FROM plans p JOIN jobs j ON j.id=p.job_id AND j.tenant_id=p.tenant_id
                             WHERE p.tenant_id=? AND j.source='builder' AND j.status<>'cancelled'
                             ORDER BY j.created_at DESC LIMIT 100""", (tenant,)).fetchall()
        plan_ids = [r["plan_id"] for r in rows]
        versions, builds, sites = {}, {}, {}
        if plan_ids:
            marks = ",".join("?" * len(plan_ids))
            for a in db.execute(f"""SELECT a.id,a.plan_id,a.digest,a.created_at,r.change_request,r.base_id FROM artifacts a
                                   LEFT JOIN artifact_revisions r ON r.artifact_id=a.id
                                   WHERE a.tenant_id=? AND a.plan_id IN ({marks})""", (tenant, *plan_ids)):
                versions.setdefault(a["plan_id"], []).append(dict(a))
            for b in db.execute(f"""SELECT id,plan_id,status,error,started,artifact_id FROM artifact_builds
                                   WHERE tenant_id=? AND plan_id IN ({marks}) ORDER BY started DESC""", (tenant, *plan_ids)):
                builds.setdefault(b["plan_id"], dict(b))
            for s in db.execute(f"SELECT slug,plan_id,artifact_id,status,published_at FROM published_sites WHERE tenant_id=? AND plan_id IN ({marks})",
                                (tenant, *plan_ids)):
                sites.setdefault(s["plan_id"], []).append(dict(s))
    started = {b["artifact_id"]: b["started"] for bl in [builds.values()] for b in bl if b.get("artifact_id")}
    apps = []
    for r in rows:
        name, kind, requirement = _parse(r["description"])
        items = versions.get(r["plan_id"], [])
        items.sort(key=lambda v: (v.get("created_at") or started.get(v["id"]) or 0, v["id"]))
        build = builds.get(r["plan_id"])
        if build and build["status"] in ("queued", "running") and time.time() - build["started"] > 2700:
            build = {**build, "status": "failed", "error": "The build was interrupted. Please retry."}
        apps.append({
            "plan_id": r["plan_id"], "job_id": r["job_id"], "name": name, "app_type": kind,
            "app_type_label": APP_TYPES.get(kind, APP_TYPES["business"])["label"], "requirement": requirement,
            "plan_status": r["plan_status"], "created_at": r["created_at"],
            "versions": [{"id": v["id"], "digest": v["digest"], "label": f"Version {i + 1}",
                          "note": v.get("change_request") or "Initial build", "created_at": v.get("created_at")} for i, v in enumerate(items)],
            "build": {"id": build["id"], "status": "running" if build["status"] == "queued" else build["status"], "error": build["error"],
                      "started": build["started"]} if build else None,
            "sites": sites.get(r["plan_id"], []),
        })
    return apps


def archive(uid, tenant, plan_id):
    with connection() as db:
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Only owners and admins can remove apps")
        row = db.execute("SELECT job_id FROM plans WHERE id=? AND tenant_id=?", (plan_id, tenant)).fetchone()
        if not row:
            raise LookupError("App not found")
        if db.execute("SELECT 1 FROM published_sites WHERE plan_id=? AND status='live'", (plan_id,)).fetchone():
            raise ValueError("Take the app offline before removing it")
        db.execute("UPDATE jobs SET status='cancelled' WHERE id=? AND tenant_id=?", (row["job_id"], tenant))
    return {"removed": True}


# ---------------------------------------------------------------- GitHub

def _github(row_secret, method, path, body=None):
    headers = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + row_secret, "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "Aadhi-App-Builder"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    status, _, raw = connector_http.request(method, "https://api.github.com" + path, headers=headers, body=data, timeout=30)
    try:
        payload = json.loads(raw.decode() or "null")
    except ValueError:
        payload = None
    return status, payload


def github_connections(uid, tenant):
    return [{"id": c["id"], "name": c["name"], "status": c["last_test"]["status"]}
            for c in connectors.list_connectors(uid, tenant) if c["template"] == "rest_github" and c["status"] == "active"]


def push_to_github(uid, tenant, artifact_id, connector_id, repo, branch="main", message=None, private=True, create=True):
    """Commit every file of an app version to a GitHub repository in one commit (creating the repo if asked)."""
    from . import artifacts
    if not REPO.match(repo or ""):
        raise ValueError("Repository must look like owner/name")
    if not BRANCH.match(branch or "") or ".." in branch:
        raise ValueError("Invalid branch name")
    with connection() as db:
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Only owners and admins can push code")
        row = db.execute("SELECT * FROM connectors WHERE id=? AND tenant_id=? AND template='rest_github' AND status='active'", (connector_id, tenant)).fetchone()
        if not row:
            raise LookupError("Connect GitHub in Integrations first")
    artifact = artifacts.get(uid, tenant, artifact_id)
    files = json.loads(artifact["files"])
    token = connectors._decrypt(row["secret"])
    owner, name = repo.split("/", 1)
    status, info = _github(token, "GET", f"/repos/{owner}/{name}")
    created = False
    if status == 404 and create:
        status, me = _github(token, "GET", "/user")
        if status != 200:
            raise PermissionError("GitHub rejected the token")
        path = "/user/repos" if me.get("login", "").lower() == owner.lower() else f"/orgs/{owner}/repos"
        status, info = _github(token, "POST", path, {"name": name, "private": bool(private), "auto_init": True,
                                                     "description": f"Built with Aadhi App Builder"})
        if status not in (200, 201):
            raise ValueError("Could not create the repository: " + str((info or {}).get("message", status)))
        created = True
        time.sleep(1)
    elif status in (401, 403):
        raise PermissionError("GitHub rejected the token or it cannot see this repository")
    elif status != 200:
        raise LookupError("Repository not found. Tick 'create it' or check the name.")
    default = (info or {}).get("default_branch") or "main"
    status, ref = _github(token, "GET", f"/repos/{owner}/{name}/git/ref/heads/{branch}")
    parent = None
    if status == 200:
        parent = ref["object"]["sha"]
    else:
        status, base = _github(token, "GET", f"/repos/{owner}/{name}/git/ref/heads/{default}")
        if status == 200:
            parent = base["object"]["sha"]
    blobs = {}
    for path, body in sorted(files.items()):
        status, blob = _github(token, "POST", f"/repos/{owner}/{name}/git/blobs",
                               {"content": base64.b64encode(body.encode()).decode(), "encoding": "base64"})
        if status != 201:
            raise ValueError("GitHub refused a file: " + str((blob or {}).get("message", status)))
        blobs[path] = blob["sha"]
    commit_message = (message or f"Aadhi App Builder: version {artifact_id[:8]}").strip()[:500]

    def commit_and_update(paths):
        tree = [{"path": p, "mode": "100755" if p.endswith(".sh") else "100644", "type": "blob", "sha": blobs[p]} for p in paths]
        status, new_tree = _github(token, "POST", f"/repos/{owner}/{name}/git/trees", {"tree": tree})
        if status != 201:
            raise ValueError("GitHub refused the file tree")
        status, commit = _github(token, "POST", f"/repos/{owner}/{name}/git/commits",
                                 {"message": commit_message, "tree": new_tree["sha"], "parents": [parent] if parent else []})
        if status != 201:
            raise ValueError("GitHub refused the commit")
        if parent and _github(token, "GET", f"/repos/{owner}/{name}/git/ref/heads/{branch}")[0] == 200:
            status, _ = _github(token, "PATCH", f"/repos/{owner}/{name}/git/refs/heads/{branch}", {"sha": commit["sha"], "force": False})
        else:
            status, _ = _github(token, "POST", f"/repos/{owner}/{name}/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit["sha"]})
        return status, commit

    paths = sorted(blobs)
    workflows = [p for p in paths if p.startswith(".github/workflows/")]
    status, commit = commit_and_update(paths)
    workflow_skipped = False
    if status not in (200, 201) and workflows:
        # Tokens without the "workflow" permission cannot add GitHub Actions; push the app without them.
        status, commit = commit_and_update([p for p in paths if p not in workflows])
        workflow_skipped = status in (200, 201)
    if status not in (200, 201):
        raise ValueError("GitHub did not accept the branch update (someone may have pushed in between; push again)")
    url = f"https://github.com/{owner}/{name}/tree/{branch}"
    with connection() as db:
        connectors._audit(db, tenant, uid, "workspace", "github.push", "ok", connector=dict(row), detail=f"{repo}@{branch} {commit['sha'][:10]}")
        notifications.notify(db, tenant, "success", f"App pushed to GitHub: {repo}", f"{len(files)} files on {branch}", "/builder")
    apk = bool(workflows) and not workflow_skipped
    return {"repo": repo, "branch": branch, "commit": commit["sha"], "url": url, "files": len(files), "created": created,
            "apk_build": apk, "actions_url": f"https://github.com/{owner}/{name}/actions" if apk else None,
            "workflow_skipped": workflow_skipped}
