"""Publish verified Application Factory bundles as live, sandboxed static sites.

A site is served from an immutable artifact digest. Responses carry a CSP
sandbox without allow-same-origin, so published code runs in an opaque origin
and cannot read the workspace's storage or call its API with a session.
"""
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import time
from pathlib import PurePosixPath

from .application_factory import validate_files
from .identity import require_membership
from .storage import connection

SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
RESERVED = {"www", "api", "app", "admin", "aadhi", "workspace", "static", "assets", "preview", "sites", "mail"}
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".json": "application/json"}
SITE_CSP = ("sandbox allow-scripts allow-forms allow-modals allow-popups allow-downloads; default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "font-src 'self' data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; "
            "frame-ancestors 'self'")


# Sandboxed documents without their own origin cannot use Web Storage; give them an in-memory one.
STORAGE_SHIM = ("<script>(function(){function S(){var d={};return{getItem:function(k){return Object.prototype.hasOwnProperty.call(d,k)?d[k]:null},"
                "setItem:function(k,v){d[k]=String(v)},removeItem:function(k){delete d[k]},clear:function(){d={}},key:function(i){return Object.keys(d)[i]||null},"
                "get length(){return Object.keys(d).length}}}['localStorage','sessionStorage'].forEach(function(n){try{window[n].getItem('x')}catch(e){"
                "Object.defineProperty(window,n,{value:S(),configurable:true})}})})();</script>")


def own_origin_csp():
    """For sites served on their own subdomain the sandbox may keep that origin (persistent storage)."""
    return SITE_CSP.replace("sandbox allow-scripts", "sandbox allow-scripts allow-same-origin", 1)


def with_storage_shim(body, content_type):
    if not content_type.startswith("text/html"):
        return body
    text = body.decode("utf-8")
    lowered = text.lower()
    index = lowered.find("<head>")
    if index != -1:
        index += len("<head>")
    else:
        index = lowered.find("<html")
        index = lowered.find(">", index) + 1 if index != -1 else 0
    return (text[:index] + STORAGE_SHIM + text[index:]).encode("utf-8")


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS published_sites (
            slug TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
            plan_id TEXT NOT NULL REFERENCES plans(id), artifact_id TEXT NOT NULL REFERENCES artifacts(id),
            digest TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL,
            published_by TEXT NOT NULL REFERENCES users(id), published_at BIGINT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS site_releases (
            id TEXT PRIMARY KEY, slug TEXT NOT NULL, tenant_id TEXT NOT NULL REFERENCES tenants(id),
            artifact_id TEXT NOT NULL, digest TEXT NOT NULL, action TEXT NOT NULL,
            actor TEXT NOT NULL REFERENCES users(id), occurred_at BIGINT NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS platform_secrets (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO platform_secrets(name,value) VALUES (?,?)", ("preview_signing", secrets.token_hex(32)))


def _verified_artifact(db, tenant, artifact_id):
    row = db.execute(
        """SELECT a.plan_id, a.files, a.digest, a.blueprint, (
             SELECT v.status FROM artifact_validations v
             WHERE v.tenant_id=a.tenant_id AND v.artifact_id=a.id AND v.digest=a.digest
             ORDER BY v.created_at DESC, v.id DESC LIMIT 1) AS validation_status
           FROM artifacts a JOIN plans p ON p.id=a.plan_id AND p.tenant_id=a.tenant_id
           WHERE a.id=? AND a.tenant_id=? AND p.status='approved'""", (artifact_id, tenant)).fetchone()
    if not row:
        raise LookupError("Approved source bundle not found")
    if hashlib.sha256(row["files"].encode()).hexdigest() != row["digest"]:
        raise ValueError("Source bundle integrity check failed")
    return row


def _release(db, slug, tenant, artifact_id, digest, action, uid):
    db.execute("INSERT INTO site_releases VALUES (?,?,?,?,?,?,?,?)",
               (secrets.token_hex(8), slug, tenant, artifact_id, digest, action, uid, int(time.time())))


def publish(uid, tenant, artifact_id, slug):
    slug = (slug or "").strip().lower()
    if not SLUG.match(slug) or slug in RESERVED:
        raise ValueError("Use 3 to 40 lowercase letters, numbers and hyphens for the site address")
    from .agent_hosts import label_in_use
    if label_in_use(slug):
        raise FileExistsError("That address belongs to one of your agents. Choose another name for the app")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Administrator required")
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        row = _verified_artifact(db, tenant, artifact_id)
        if row["validation_status"] != "static_passed":
            raise ValueError("Run the checks and fix any issues before publishing")
        title = (json.loads(row["blueprint"]).get("title") or slug)[:200]
        existing = db.execute("SELECT tenant_id FROM published_sites WHERE slug=?", (slug,)).fetchone()
        if existing and existing["tenant_id"] != tenant:
            raise FileExistsError("That address is already taken")
        now = int(time.time())
        if existing:
            db.execute("UPDATE published_sites SET plan_id=?,artifact_id=?,digest=?,title=?,status='live',published_by=?,published_at=? WHERE slug=?",
                       (row["plan_id"], artifact_id, row["digest"], title, uid, now, slug))
        else:
            db.execute("INSERT INTO published_sites VALUES (?,?,?,?,?,?,?,?,?)",
                       (slug, tenant, row["plan_id"], artifact_id, row["digest"], title, "live", uid, now))
        _release(db, slug, tenant, artifact_id, row["digest"], "publish", uid)
    return {"slug": slug, "artifact_id": artifact_id, "digest": row["digest"], "status": "live", "title": title}


def unpublish(uid, tenant, slug):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Administrator required")
        row = db.execute("SELECT artifact_id,digest FROM published_sites WHERE slug=? AND tenant_id=? AND status='live'", (slug, tenant)).fetchone()
        if not row:
            raise LookupError("Live site not found")
        db.execute("UPDATE published_sites SET status='offline' WHERE slug=? AND tenant_id=?", (slug, tenant))
        _release(db, slug, tenant, row["artifact_id"], row["digest"], "unpublish", uid)
    return {"slug": slug, "status": "offline"}


def list_sites(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        sites = [dict(r) for r in db.execute(
            """SELECT s.slug,s.plan_id,s.artifact_id,s.digest,s.title,s.status,s.published_at,u.email AS published_by
               FROM published_sites s JOIN users u ON u.id=s.published_by WHERE s.tenant_id=? ORDER BY s.published_at DESC""", (tenant,))]
        for site in sites:
            site["releases"] = [dict(r) for r in db.execute(
                """SELECT r.artifact_id,r.digest,r.action,r.occurred_at,u.email AS actor FROM site_releases r
                   JOIN users u ON u.id=r.actor WHERE r.slug=? AND r.tenant_id=? ORDER BY r.occurred_at DESC, r.id LIMIT 20""",
                (site["slug"], tenant))]
    return sites


def _secret():
    with connection() as db:
        return db.execute("SELECT value FROM platform_secrets WHERE name='preview_signing'").fetchone()["value"].encode()


def preview_token(uid, tenant, artifact_id, ttl=3600):
    with connection() as db:
        require_membership(db, uid, tenant)
        if not db.execute("SELECT 1 FROM artifacts WHERE id=? AND tenant_id=?", (artifact_id, tenant)).fetchone():
            raise LookupError("Source bundle not found")
    expires = int(time.time()) + ttl
    body = f"{tenant}.{artifact_id}.{expires}"
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return {"token": f"{artifact_id}.{expires}.{signature}", "expires_at": expires, "tenant": tenant}


def _files_for(db, tenant, artifact_id):
    row = db.execute("SELECT files,digest FROM artifacts WHERE id=? AND tenant_id=?", (artifact_id, tenant)).fetchone()
    if not row or hashlib.sha256(row["files"].encode()).hexdigest() != row["digest"]:
        raise LookupError("Not found")
    return validate_files(json.loads(row["files"]))


def site_file(slug, path):
    with connection() as db:
        site = db.execute("SELECT tenant_id,artifact_id FROM published_sites WHERE slug=? AND status='live'", (slug,)).fetchone()
        if not site:
            raise LookupError("Not found")
        return _lookup(_files_for(db, site["tenant_id"], site["artifact_id"]), path)


def preview_file(tenant, token, path):
    try:
        artifact_id, expires, signature = token.split(".")
        expires_at = int(expires)
    except ValueError:
        raise LookupError("Not found") from None
    expected = hmac.new(_secret(), f"{tenant}.{artifact_id}.{expires_at}".encode(), hashlib.sha256).hexdigest()[:32]
    if expires_at < time.time() or not hmac.compare_digest(expected, signature):
        raise LookupError("Not found")
    with connection() as db:
        return _lookup(_files_for(db, tenant, artifact_id), path)


def _lookup(files, path):
    name = path or "index.html"
    if name.endswith("/"):
        name += "index.html"
    if name not in files:
        if PurePosixPath(name).suffix:
            raise LookupError("Not found")
        name = "index.html"
    suffix = PurePosixPath(name).suffix
    # Project sources (Dart, Kotlin, Solidity, Python...) are shown as text, never run in the browser.
    return files[name].encode("utf-8"), CONTENT_TYPES.get(suffix) or "text/plain; charset=utf-8"
