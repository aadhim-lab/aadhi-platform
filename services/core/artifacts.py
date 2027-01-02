"""Tenant-scoped immutable source artifacts. No generated code is executed."""
import json
import hashlib
import logging
import os
import threading
import time
import uuid
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from .storage import connection
from .static_validation import check_documents, document_issues
from .identity import require_membership
from .application_factory import blueprint, source, validate_files, revise_source, RevisionError

def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS artifacts (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
        plan_id TEXT NOT NULL REFERENCES plans(id), blueprint TEXT NOT NULL,
        files TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL)""")

    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS artifact_revisions (
        artifact_id TEXT PRIMARY KEY REFERENCES artifacts(id),
        base_id TEXT NOT NULL REFERENCES artifacts(id),
        change_request TEXT NOT NULL)""")

    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS artifact_validations (
        id TEXT PRIMARY KEY, artifact_id TEXT NOT NULL REFERENCES artifacts(id),
        tenant_id TEXT NOT NULL REFERENCES tenants(id), digest TEXT NOT NULL,
        status TEXT NOT NULL, exit_code INTEGER NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS artifact_validation_details (
            validation_id TEXT PRIMARY KEY REFERENCES artifact_validations(id),
            issues TEXT NOT NULL)""")
        db.execute("""CREATE INDEX IF NOT EXISTS artifact_validations_latest
            ON artifact_validations (tenant_id, artifact_id, created_at DESC, id)""")

    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS artifact_previews (
        tenant_id TEXT NOT NULL REFERENCES tenants(id),
        plan_id TEXT NOT NULL REFERENCES plans(id),
        artifact_id TEXT NOT NULL REFERENCES artifacts(id),
        PRIMARY KEY (tenant_id, plan_id))""")

    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS artifact_builds (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
        plan_id TEXT NOT NULL REFERENCES plans(id), user_id TEXT NOT NULL,
        base_id TEXT, change_request TEXT, status TEXT NOT NULL,
        artifact_id TEXT, digest TEXT, error TEXT, started REAL NOT NULL)""")
        from .scheduling import add_columns
        add_columns(db, "artifact_builds", {"heartbeat": "REAL", "attempts": "INTEGER NOT NULL DEFAULT 0", "finished": "REAL",
                                            "progress": "TEXT", "checkpoint": "TEXT"})
        add_columns(db, "artifacts", {"created_at": "REAL"})

def activate_preview(uid, tenant, plan_id, artifact_id):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Administrator required")
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        row = db.execute(
            """SELECT a.files, a.digest, (
                SELECT v.status FROM artifact_validations v
                WHERE v.tenant_id=a.tenant_id AND v.artifact_id=a.id AND v.digest=a.digest
                ORDER BY v.created_at DESC, v.id DESC LIMIT 1
            ) AS validation_status FROM artifacts a JOIN plans p ON p.id=a.plan_id AND p.tenant_id=a.tenant_id
            WHERE a.id=? AND a.tenant_id=? AND a.plan_id=? AND p.status='approved'""",
            (artifact_id, tenant, plan_id),
        ).fetchone()
        if not row:
            raise LookupError("Approved plan or source bundle not found")
        if row["validation_status"] != "static_passed" or hashlib.sha256(row["files"].encode()).hexdigest() != row["digest"]:
            raise ValueError("A verified source bundle with passing static checks is required")
        db.execute(
            """INSERT INTO artifact_previews (tenant_id, plan_id, artifact_id) VALUES (?, ?, ?)
            ON CONFLICT (tenant_id, plan_id) DO UPDATE SET artifact_id=excluded.artifact_id""",
            (tenant, plan_id, artifact_id),
        )
    return {"plan_id": plan_id, "artifact_id": artifact_id}

def create(uid,tenant,pid,*,base_id=None,change_request=None,restore=False,checkpoint=None):
    from . import ai_plans
    ai_plans.use_tenant(tenant)
    if restore and (base_id is None or change_request is not None):
        raise ValueError("Select one source bundle to restore")
    with connection() as db:
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        row=db.execute("SELECT j.description FROM plans p JOIN jobs j ON p.job_id=j.id AND p.tenant_id=j.tenant_id WHERE p.id=? AND p.tenant_id=? AND p.status='approved'",(pid,tenant)).fetchone()
        if not row:
            raise LookupError("Approved plan required")
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
    if base_id is None:
        state=checkpoint.state if checkpoint is not None else {}
        if "blueprint" in state:
            design=state["blueprint"]
        else:
            if checkpoint is not None:
                checkpoint.save("Designing the app blueprint")
            if checkpoint is not None:
                from .factory_engine import step
                with step(checkpoint,"blueprint"):
                    design=blueprint(row["description"])
            else:
                design=blueprint(row["description"])
            if checkpoint is not None:
                state["blueprint"]=design
                checkpoint.save()
        files=source(design,checkpoint=checkpoint)["files"] if checkpoint is not None else source(design)["files"]
    else:
        base=get(uid,tenant,base_id)
        if base["plan_id"]!=pid:
            raise LookupError("Source bundle not found for this plan")
        design=json.loads(base["blueprint"])
        files=json.loads(base["files"])
        if restore:
            change_request="Restored this source bundle as a new version"
        else:
            from . import app_kit, store_kit
            # Revisions send the model one spec or one file at a time, so the largest of those is what must fit.
            if app_kit.is_kit(files):
                context=json.dumps(app_kit.revision_context(files))
            elif store_kit.is_store(files):
                context=files["store.json"]
            else:
                context=max(files.values(),key=lambda body:len(body.encode("utf-8")))
            if len(context.encode("utf-8"))>_revision_limit():
                raise ValueError("Source bundle exceeds the revision context limit")
            files=revise_source(files,change_request,checkpoint=checkpoint) if checkpoint is not None else revise_source(files,change_request)
    payload=base["files"] if restore else json.dumps(validate_files(files),sort_keys=True)
    validation_code=_static_validation_code(files) if base_id is not None else None
    digest=hashlib.sha256(payload.encode()).hexdigest()
    aid=str(uuid.uuid4())
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,uid,tenant) not in ("owner","admin") or db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?",(tenant,)).fetchone():
            raise PermissionError("Generation stopped")
        if restore and not db.execute(
            "SELECT 1 FROM plans WHERE id=? AND tenant_id=? AND status='approved'", (pid,tenant)
        ).fetchone():
            raise LookupError("Approved plan required")
        db.execute("INSERT INTO artifacts(id,tenant_id,plan_id,blueprint,files,digest,status,created_at) VALUES (?,?,?,?,?,?,?,?)",(aid,tenant,pid,json.dumps(design),payload,digest,"untrusted_source",time.time()))
        if base_id is not None:
            db.execute("INSERT INTO artifact_revisions VALUES (?,?,?)",(aid,base_id,change_request))
            _write_validation(db,tenant,aid,digest,validation_code)
    return {"id":aid,"digest":digest,"status":"untrusted_source"}

def _revision_limit():
    """Largest spec or file a revision may send to the model: large when App Builder writes with a cloud model."""
    if os.environ.get("AADHI_FACTORY_REVISION_LIMIT"):
        return int(os.environ["AADHI_FACTORY_REVISION_LIMIT"])
    large=bool(os.environ.get("AADHI_FACTORY_MODEL")) or os.environ.get("AADHI_AI_PROVIDER")=="anthropic"
    if not large:
        try:
            from .factory_engine import candidates
            large=any(c[0]!="local" for c in candidates())
        except Exception:  # noqa: BLE001 - no model configured: keep the small limit
            large=False
    return 400000 if large else 24000

def get(uid,tenant,aid):
    with connection() as db:
        require_membership(db,uid,tenant)
        row=db.execute("SELECT a.id,a.plan_id,a.blueprint,a.files,a.digest,a.status,r.base_id,r.change_request FROM artifacts a LEFT JOIN artifact_revisions r ON r.artifact_id=a.id WHERE a.id=? AND a.tenant_id=?",(aid,tenant)).fetchone()
        if not row:
            raise LookupError("Artifact not found")
        result=dict(row)
        if hashlib.sha256(result["files"].encode()).hexdigest()!=result["digest"]:
            raise ValueError("Artifact integrity check failed")
        validate_files(json.loads(result["files"]))
        return result

def source_archive(verified_artifact):
    """Package the files returned by get() without executing the source."""
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, body in json.loads(verified_artifact["files"]).items():
            archive.writestr(name, body.encode("utf-8"))
    return buffer.getvalue()


def list_artifacts(uid,tenant):
    with connection() as db:
        require_membership(db,uid,tenant)
        return [dict(row) for row in db.execute(
            """SELECT a.id, a.plan_id, a.digest, a.status,
                      v.status AS validation_status, v.created_at AS validated_at,
                      CASE WHEN preview.artifact_id = a.id THEN 1 ELSE 0 END AS active_preview
                 FROM artifacts a
                 LEFT JOIN artifact_previews preview ON preview.tenant_id = a.tenant_id AND preview.plan_id = a.plan_id
                 LEFT JOIN artifact_validations v ON v.id = (
                    SELECT history.id FROM artifact_validations history
                    WHERE history.tenant_id = a.tenant_id AND history.artifact_id = a.id
                      AND history.digest = a.digest
                    ORDER BY history.created_at DESC, history.id LIMIT 1
                 )
                 WHERE a.tenant_id = ?
                 ORDER BY active_preview DESC, CASE WHEN v.created_at IS NULL THEN 1 ELSE 0 END,
                          v.created_at DESC, a.id
                 LIMIT 100""", (tenant,))]

def _write_validation(db, tenant, artifact_id, digest, code):
    validation_id=str(uuid.uuid4())
    status="static_passed" if code==0 else "validation_failed"
    db.execute("INSERT INTO artifact_validations(id,artifact_id,tenant_id,digest,status,exit_code) VALUES (?,?,?,?,?,?)",
               (validation_id,artifact_id,tenant,digest,status,code))
    return validation_id


def _static_validation_code(files):
    try:
        check_documents(files)
    except (ValueError, AssertionError, RecursionError):
        return 1
    return 0


def run_static_validation(uid, tenant, artifact_id):
    with connection() as db:
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Administrator required")
    artifact = get(uid, tenant, artifact_id)
    issues = document_issues(json.loads(artifact["files"]))
    code = int(bool(issues))
    report = {
        "digest": artifact["digest"], "scope": "static_structure_only",
        "status": "validation_failed" if code else "static_passed", "exit_code": code,
    }
    validation_id = record_validation(uid, tenant, artifact_id, report, issues=issues)
    return {"id": validation_id, **report, "issues": issues}


def record_validation(uid,tenant,aid,report,*,issues=None):
    # Trusted operator only; never expose this writer as a customer endpoint.
    code=report["exit_code"]
    if type(code) is not int or not -255<=code<=255:
        raise ValueError("Invalid exit code")
    status="static_passed" if code==0 else "validation_failed"
    if report["status"]!=status or report["scope"]!="static_structure_only":
        raise ValueError("Invalid validation report")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,uid,tenant) not in ("owner","admin"):
            raise PermissionError("Administrator required")
        row=db.execute("SELECT files,digest FROM artifacts WHERE id=? AND tenant_id=?",(aid,tenant)).fetchone()
        if not row:
            raise LookupError("Artifact not found")
        if row["digest"]!=report["digest"] or hashlib.sha256(row["files"].encode()).hexdigest()!=row["digest"]:
            raise ValueError("Artifact integrity check failed")
        validation_id = _write_validation(db,tenant,aid,row["digest"],code)
        if issues:
            db.execute("INSERT INTO artifact_validation_details VALUES (?,?)",
                       (validation_id, json.dumps(issues)))
        return validation_id

def list_validations(uid,tenant,aid):
    with connection() as db:
        require_membership(db,uid,tenant)
        if not db.execute("SELECT 1 FROM artifacts WHERE id=? AND tenant_id=?",(aid,tenant)).fetchone():
            raise LookupError("Artifact not found")
        rows = db.execute(
            """SELECT v.id,v.digest,v.status,v.exit_code,v.created_at,d.issues
            FROM artifact_validations v LEFT JOIN artifact_validation_details d ON d.validation_id=v.id
            WHERE v.tenant_id=? AND v.artifact_id=? ORDER BY v.created_at DESC,v.id LIMIT 100""", (tenant,aid))
        result = []
        for row in rows:
            report = dict(row)
            issues = report.pop("issues")
            if issues is not None:
                report["issues"] = json.loads(issues)
            result.append(report)
        return result


# Background builds: a local model can need many minutes to write an app, longer than
# any proxy timeout, so the browser starts a build and polls for its result.
_log = logging.getLogger("aadhi.builds")


def _stale_after():
    return float(os.environ.get("AADHI_FACTORY_BUILD_STALE", "900"))


def start_build(uid, tenant, pid, *, base_id=None, change_request=None, runner=None):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Administrator required")
        if not db.execute("SELECT 1 FROM plans WHERE id=? AND tenant_id=? AND status='approved'", (pid, tenant)).fetchone():
            raise LookupError("Approved plan required")
        if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone():
            raise PermissionError("Tenant stopped")
        running = db.execute(
            "SELECT id FROM artifact_builds WHERE tenant_id=? AND plan_id=? AND status='running' AND COALESCE(heartbeat,started)>? ORDER BY started DESC LIMIT 1",
            (tenant, pid, time.time() - _stale_after()),
        ).fetchone()
        if running:
            return {"id": running["id"], "status": "running"}
        queued = db.execute(
            "SELECT id FROM artifact_builds WHERE tenant_id=? AND plan_id=? AND status='queued' ORDER BY started DESC LIMIT 1", (tenant, pid)).fetchone()
        if queued:
            return {"id": queued["id"], "status": "running"}
        bid = str(uuid.uuid4())
        in_worker = runner is None and os.environ.get("AADHI_BUILDS_IN_WORKER") == "1"
        db.execute(
            "INSERT INTO artifact_builds (id,tenant_id,plan_id,user_id,base_id,change_request,status,started,heartbeat) VALUES (?,?,?,?,?,?,?,?,?)",
            (bid, tenant, pid, uid, base_id, change_request, "queued" if in_worker else "running", time.time(), time.time()),
        )
    if in_worker:
        # The worker process runs the build, so it survives page changes, sign-outs and API restarts.
        return {"id": bid, "status": "running"}
    work = runner or _run_build
    threading.Thread(target=work, args=(bid, uid, tenant, pid, base_id, change_request), daemon=True, name="build-" + bid[:8]).start()
    return {"id": bid, "status": "running"}


_active = set()
_active_lock = threading.Lock()
MAX_PARALLEL_BUILDS = int(os.environ.get("AADHI_PARALLEL_BUILDS", "2"))


def _max_attempts():
    return int(os.environ.get("AADHI_BUILD_MAX_ATTEMPTS", "8"))


def run_queued_builds():
    """Worker: restart builds whose process died, and start queued builds (a few in parallel)."""
    from . import accounts
    ended = accounts.paused_tenants()
    now = time.time()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        # Builds keep their finished steps (and the text of the step in progress), so a restart costs little:
        # resume them through several deploys or restarts before giving up.
        limit = _max_attempts()
        db.execute("""UPDATE artifact_builds SET status='queued' WHERE status='running' AND COALESCE(heartbeat,started)<? AND COALESCE(attempts,0)<?""", (now - 120, limit))
        db.execute("""UPDATE artifact_builds SET status='failed',error='The build was interrupted too many times. Please retry: finished steps are kept.' WHERE status='running'
                      AND COALESCE(heartbeat,started)<? AND COALESCE(attempts,0)>=?""", (now - 120, limit))
        with _active_lock:
            free = MAX_PARALLEL_BUILDS - len(_active)
        rows = db.execute(f"SELECT * FROM artifact_builds WHERE status='queued' AND tenant_id NOT IN {ended} ORDER BY started LIMIT ?", (max(0, free),)).fetchall() if free > 0 else []
        for row in rows:
            db.execute("UPDATE artifact_builds SET status='running',heartbeat=?,attempts=COALESCE(attempts,0)+1 WHERE id=?", (now, row["id"]))
    for row in rows:
        with _active_lock:
            _active.add(row["id"])
        def work(r=dict(row)):
            try:
                _run_build(r["id"], r["user_id"], r["tenant_id"], r["plan_id"], r["base_id"], r["change_request"])
            finally:
                with _active_lock:
                    _active.discard(r["id"])
        threading.Thread(target=work, daemon=True, name="build-" + row["id"][:8]).start()
    return bool(rows)


def _heartbeat(bid, stop):
    while not stop.wait(20):
        try:
            with connection() as db:
                db.execute("UPDATE artifact_builds SET heartbeat=? WHERE id=? AND status='running'", (time.time(), bid))
        except Exception:
            _log.warning("Build heartbeat failed", exc_info=True)


class BuildCheckpoint:
    """Finished steps of a build (blueprint, files written so far) kept in the database.

    A build restarted after a crash or a deploy, or retried after a failure, picks up the
    finished steps instead of asking the model again.
    """

    def __init__(self, bid, tenant, pid, base_id, change_request):
        self.bid = bid
        self.state = {}
        with connection() as db:
            row = db.execute("SELECT checkpoint FROM artifact_builds WHERE id=?", (bid,)).fetchone()
            raw = row["checkpoint"] if row else None
            if not raw:
                # A retry of a build that failed for the same app and change resumes its work.
                prior = db.execute(
                    """SELECT checkpoint FROM artifact_builds WHERE tenant_id=? AND plan_id=? AND id<>? AND status='failed'
                       AND checkpoint IS NOT NULL AND COALESCE(base_id,'')=? AND COALESCE(change_request,'')=?
                       AND started>? ORDER BY started DESC LIMIT 1""",
                    (tenant, pid, bid, base_id or "", change_request or "", time.time() - 7 * 86400)).fetchone()
                raw = prior["checkpoint"] if prior else None
        if raw:
            try:
                self.state = json.loads(raw)
            except ValueError:
                self.state = {}

    _lock = threading.Lock()

    def save(self, progress=None):
        if progress is None:
            with self._lock:  # steps may run in parallel threads
                for _ in range(5):
                    try:
                        payload = json.dumps(self.state, ensure_ascii=False)
                        break
                    except RuntimeError:  # another step changed the state mid-dump
                        time.sleep(0.05)
                else:
                    return
        with connection() as db:
            if progress is None:
                db.execute("UPDATE artifact_builds SET checkpoint=?, heartbeat=? WHERE id=?",
                           (payload, time.time(), self.bid))
            else:
                db.execute("UPDATE artifact_builds SET progress=?, heartbeat=? WHERE id=?", (progress[:200], time.time(), self.bid))


def _run_build(bid, uid, tenant, pid, base_id, change_request):
    status, artifact_id, digest, error = "failed", None, None, None
    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(bid, stop), daemon=True).start()
    try:
        checkpoint = BuildCheckpoint(bid, tenant, pid, base_id, change_request)
        result = create(uid, tenant, pid, base_id=base_id, change_request=change_request, checkpoint=checkpoint)
        status, artifact_id, digest = "succeeded", result["id"], result["digest"]
    except PermissionError:
        error = "Generation was stopped or is not allowed for your role."
    except LookupError:
        error = "The approved plan or source version was not found."
    except RevisionError as exc:
        _log.warning("Build %s: change not applied: %s", bid, exc)
        error = str(exc)
    except ValueError as exc:
        _log.warning("Build %s: unusable model output: %s", bid, exc)
        error = str(exc) if str(exc) == "Source bundle exceeds the revision context limit" else "The model did not return a usable app. Please retry: finished steps are kept."
    except Exception:
        _log.exception("Build %s failed", bid)
        error = "The model did not finish the app. Please retry: finished steps are kept."
    finally:
        stop.set()
    with connection() as db:
        db.execute(
            "UPDATE artifact_builds SET status=?, artifact_id=?, digest=?, error=?, finished=? WHERE id=?",
            (status, artifact_id, digest, error, time.time(), bid),
        )
        try:
            from . import notifications
            title = "Your app is ready" if status == "succeeded" else "An app build did not finish"
            notifications.notify(db, tenant, "success" if status == "succeeded" else "failure", title,
                                 "Open App Builder to preview it." if status == "succeeded" else (error or "Please retry."), f"/builder?app={pid}")
        except Exception:
            _log.warning("Could not record the build notification", exc_info=True)


def build_status(uid, tenant, bid):
    with connection() as db:
        require_membership(db, uid, tenant)
        row = db.execute(
            "SELECT id,plan_id,base_id,status,artifact_id,digest,error,started,heartbeat,progress FROM artifact_builds WHERE id=? AND tenant_id=?",
            (bid, tenant),
        ).fetchone()
    if not row:
        raise LookupError("Build not found")
    result = dict(row)
    elapsed = time.time() - result.pop("started")
    beat = result.pop("heartbeat", None)
    quiet = time.time() - beat if beat else elapsed
    result["phase"] = result["status"]
    if result["status"] == "queued":
        result["status"] = "running"  # waiting for a free builder; clients keep polling
    # A build is only given up when its worker stopped reporting (a long build keeps beating).
    if result["status"] == "running" and result["phase"] == "running" and quiet > _stale_after():
        result["status"], result["error"] = "failed", "The build was interrupted. Please retry."
    result["elapsed_seconds"] = int(elapsed)
    return result
