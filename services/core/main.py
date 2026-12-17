from typing import Literal
from contextlib import asynccontextmanager
from pathlib import Path
import json
import sqlite3
from fastapi import FastAPI, Depends, HTTPException, Response, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
import os
from pydantic import BaseModel, Field
from . import identity, jobs, storage, plans, runtime, scheduling, artifacts, browser_sessions, assistant, ai_gateway, control_tower, erp_agent, erp_sample, sites, marketplace

ROOT = Path(__file__).resolve().parents[2]

@asynccontextmanager
async def lifespan(app):
    storage.initialize()
    plans.initialize()
    runtime.initialize()
    scheduling.initialize()
    artifacts.initialize()
    browser_sessions.initialize()
    erp_agent.initialize()
    sites.initialize()
    marketplace.initialize()
    yield

app = FastAPI(title="AADHI Foundation", version="0.2.0", lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)

def _site_host(request):
    domain = os.environ.get("AADHI_SITES_DOMAIN", "").strip().lower()
    host = request.headers.get("host", "").split(":")[0].lower()
    if domain and host.endswith("." + domain):
        label = host[:-len(domain) - 1]
        if "." not in label and label not in sites.RESERVED:
            return label
    return None

def _host(request):
    return request.headers.get("host", "").split(":")[0].lower()

def _is_shop_host(request):
    hosts = os.environ.get("AADHI_SHOP_HOSTS", "aadhi.shop,www.aadhi.shop")
    return _host(request) in {h.strip().lower() for h in hosts.split(",") if h.strip()}

def _site_response(loader, shim=True):
    try:
        body, content_type = loader()
        if shim:
            body = sites.with_storage_shim(body, content_type)
    except LookupError:
        return Response("Not found", status_code=404, media_type="text/plain")
    return Response(body, media_type=content_type.split(";")[0], headers={"Cache-Control": "no-cache"})

@app.middleware("http")
async def security_headers(request, call_next):
    slug = _site_host(request)
    if slug:
        path = request.url.path.lstrip("/")
        response = _site_response(lambda: sites.site_file(slug, path), shim=False)
    else:
        response = await call_next(request)
    if slug or request.url.path.startswith(("/sites/", "/preview/")):
        response.headers["Content-Security-Policy"] = sites.own_origin_csp() if slug else sites.SITE_CSP
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)

class Registration(Credentials):
    tenant_name: str = Field(min_length=1, max_length=120)

class Draft(BaseModel):
    description: str = Field(min_length=1, max_length=10000)

def current_user(auth: HTTPAuthorizationCredentials = Depends(bearer)):
    uid = identity.authenticate(auth.credentials) if auth else None
    if not uid:
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate":"Bearer"})
    return uid

@app.get("/api/health")
def health():
    return {"status":"ok","stage":"identity-preview"}

@app.get("/api/ready")
def readiness():
    # Keep liveness independent of storage, but fail readiness on broken schema or DB.
    try:
        with storage.connection() as db:
            db.execute("""
                SELECT id FROM tenants WHERE 1=0
                UNION ALL SELECT user_id FROM memberships WHERE 1=0
                UNION ALL SELECT user_id FROM sessions WHERE 1=0
                UNION ALL SELECT id FROM plans WHERE 1=0
                UNION ALL SELECT id FROM execution_queue WHERE 1=0
                UNION ALL SELECT id FROM schedules WHERE 1=0
            """)
    except Exception:
        raise HTTPException(status_code=503, detail="Storage unavailable")
    return {"status":"ready"}

@app.get("/api/agents")
def agents():
    return json.loads((ROOT / "agents/catalogue.json").read_text(encoding="utf-8"))

@app.get("/api/agents/capabilities")
def agent_capabilities():
    registry=runtime.factory()
    return {
        "supported": [
            str(agent["id"]) for agent in agents()
            if registry.prepare({"status":"approved","steps":[{"agent_id":str(agent["id"])}]})["status"]=="ready"
        ]
    }

@app.post("/api/register", status_code=201)
def register(body: Registration):
    try:
        return identity.register(body.email,body.password,body.tenant_name)
    except ValueError as exc:
        raise HTTPException(400,str(exc))
    except sqlite3.IntegrityError:
        raise HTTPException(409,"Registration unavailable")

@app.post("/api/login")
def login(body: Credentials, response: Response):
    response.headers["Cache-Control"]="no-store"
    token=identity.login(body.email,body.password)
    if not token:
        raise HTTPException(401,"Invalid credentials")
    return {"access_token":token,"token_type":"bearer","expires_in":3600}

@app.post("/api/logout",status_code=204)
def logout(auth: HTTPAuthorizationCredentials = Depends(bearer), uid=Depends(current_user)):
    identity.logout(auth.credentials)
    return Response(status_code=204)

@app.get("/api/me")
def me(uid=Depends(current_user)):
    with storage.connection() as db:
        rows=db.execute("SELECT t.id,t.name,m.role FROM tenants t JOIN memberships m ON t.id=m.tenant_id WHERE m.user_id=?",(uid,))
        return {"user_id":uid,"tenants":[dict(row) for row in rows]}

@app.get("/api/tenants/{tenant_id}/members")
def organization_members(tenant_id:str,uid=Depends(current_user)):
    try:
        return identity.list_members(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Team access denied")

class MemberRoleChange(BaseModel):
    email: str = Field(min_length=3,max_length=254)
    role: Literal["member","admin"]

@app.patch("/api/tenants/{tenant_id}/members",status_code=204)
def update_member_role(tenant_id:str,body:MemberRoleChange,uid=Depends(current_user)):
    try:
        identity.change_member_role(uid,tenant_id,body.email,body.role)
    except PermissionError:
        raise HTTPException(403,"Role change denied")
    except LookupError:
        raise HTTPException(404,"Team member not found")
    return Response(status_code=204)

class InviteTeammate(BaseModel):
    email: str = Field(min_length=3,max_length=254)

class RedeemInvitation(BaseModel):
    code: str = Field(min_length=43,max_length=64)

@app.post("/api/tenants/{tenant_id}/invitations",status_code=201)
def invite_teammate(tenant_id:str,body:InviteTeammate,uid=Depends(current_user)):
    try:
        return identity.create_invitation(uid,tenant_id,body.email)
    except PermissionError:
        raise HTTPException(403,"Invitation creation denied")
    except ValueError as exc:
        raise HTTPException(409,str(exc))

@app.get("/api/tenants/{tenant_id}/invitations")
def pending_invitations(tenant_id:str,uid=Depends(current_user)):
    try:
        return identity.list_invitations(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Invitation access denied")

@app.post("/api/tenants/{tenant_id}/invitations/revoke",status_code=204)
def revoke_invitation(tenant_id:str,body:InviteTeammate,uid=Depends(current_user)):
    try:
        identity.revoke_invitation(uid,tenant_id,body.email)
    except PermissionError:
        raise HTTPException(403,"Invitation revocation denied")
    return Response(status_code=204)

@app.get("/api/tenants/{tenant_id}/team-audit")
def team_audit(tenant_id:str,uid=Depends(current_user)):
    try:
        return identity.list_team_events(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Team audit access denied")

@app.post("/api/invitations/redeem")
def redeem_invitation(body:RedeemInvitation,uid=Depends(current_user)):
    try:
        return identity.accept_invitation(uid,body.code)
    except LookupError:
        raise HTTPException(404,"Invitation is invalid or expired")

@app.get("/api/tenants/{tenant_id}/jobs")
def list_jobs(tenant_id:str,uid=Depends(current_user)):
    try:
        return jobs.list_jobs(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")

@app.post("/api/tenants/{tenant_id}/jobs",status_code=201)
def create_job(tenant_id:str,body:Draft,uid=Depends(current_user)):
    try:
        return {"id":jobs.create_draft(uid,tenant_id,body.description),"status":"draft"}
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")
    except ValueError as exc:
        raise HTTPException(400,str(exc))

class Review(BaseModel):
    decision: str

class PlanRequest(BaseModel):
    agent_id: str = Field(pattern=r"^[0-9]{1,3}$")

@app.post("/api/tenants/{tenant_id}/jobs/{job_id}/plans",status_code=201)
def generate_plan(tenant_id:str,job_id:str,body:PlanRequest|None=None,uid=Depends(current_user)):
    try:
        return plans.create(uid,tenant_id,job_id,agents(),body.agent_id if body else None)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")
    except LookupError:
        raise HTTPException(404,"Job not found")
    except ValueError:
        if body:
            raise HTTPException(422,"The agent is unavailable or the draft has invalid inputs.")
        raise HTTPException(502,"AI planning could not produce a valid plan. Choose a specific agent or retry.")
    except Exception:
        raise HTTPException(502,"AI planning is temporarily unavailable. Choose a specific agent or retry.")

@app.get("/api/tenants/{tenant_id}/jobs/{job_id}/plans")
def get_plans(tenant_id:str,job_id:str,uid=Depends(current_user)):
    try:
        return plans.list_plans(uid,tenant_id,job_id)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")

class RevisionStep(PlanRequest):
    task: str = Field(min_length=1,max_length=10000)

class PlanRevision(BaseModel):
    steps: list[RevisionStep] = Field(min_length=1,max_length=20)

@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/revisions",status_code=201)
def revise_plan(tenant_id:str,plan_id:str,body:PlanRevision,uid=Depends(current_user)):
    try:
        return plans.revise(uid,tenant_id,plan_id,[step.model_dump() for step in body.steps])
    except PermissionError:
        raise HTTPException(403,"Plan editing access denied")
    except LookupError:
        raise HTTPException(404,"Pending plan not found")
    except ValueError:
        raise HTTPException(422,"Check agent availability, step inputs, and any connection to an earlier projection step.")

@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/review")
def review_plan(tenant_id:str,plan_id:str,body:Review,uid=Depends(current_user)):
    try:
        return plans.review(uid,tenant_id,plan_id,body.decision)
    except PermissionError:
        raise HTTPException(403,"Review access denied")
    except LookupError:
        raise HTTPException(404,"Pending plan not found")
    except ValueError:
        raise HTTPException(400,"Invalid decision")

@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/execute",status_code=202)
def execute_plan(tenant_id:str,plan_id:str,uid=Depends(current_user)):
    try:
        return runtime.enqueue(uid,tenant_id,plan_id)
    except PermissionError:
        raise HTTPException(403,"Execution requires approval and administrator access")
    except LookupError:
        raise HTTPException(404,"Plan not found")
    except ValueError:
        raise HTTPException(409,"Plan contains unavailable capabilities")

@app.get("/api/tenants/{tenant_id}/runs")
def execution_runs(tenant_id:str,uid=Depends(current_user),status:Literal['queued','running','succeeded','failed','cancelled'] | None=None):
    try:
        return runtime.list_runs(uid,tenant_id,status=status)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")

class ScheduleRequest(BaseModel):
    interval_seconds: int = Field(ge=300,le=2592000)

class EventRequest(BaseModel):
    event_id: str = Field(min_length=1,max_length=200)

def automation_call(fn,*args):
    try:
        return fn(*args)
    except PermissionError:
        raise HTTPException(403,"Automation access denied or stopped")
    except ValueError:
        raise HTTPException(409,"Invalid automation request")

@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/schedule")
def schedule_plan(tenant_id:str,plan_id:str,body:ScheduleRequest,uid=Depends(current_user)):
    return automation_call(scheduling.schedule,uid,tenant_id,plan_id,body.interval_seconds)

@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/event")
def trigger_event(tenant_id:str,plan_id:str,body:EventRequest,uid=Depends(current_user)):
    return automation_call(scheduling.event,uid,tenant_id,plan_id,body.event_id)

@app.post("/api/tenants/{tenant_id}/control/{action}")
def control(tenant_id:str,action:str,uid=Depends(current_user)):
    if action not in ("stop","resume"):
        raise HTTPException(400,"Invalid control")
    return automation_call(runtime.control,uid,tenant_id,action)

@app.post("/api/tenants/{tenant_id}/runs/{run_id}/cancel")
def cancel_run(tenant_id:str,run_id:str,uid=Depends(current_user)):
    return automation_call(runtime.control,uid,tenant_id,"cancel",run_id)

@app.get("/api/tenants/{tenant_id}/schedules")
def list_schedules(tenant_id:str,uid=Depends(current_user)):
    return automation_call(scheduling.list_schedules,uid,tenant_id)

class ScheduleStateRequest(BaseModel):
    paused: bool

@app.patch("/api/tenants/{tenant_id}/schedules/{schedule_id}")
def update_schedule_state(tenant_id:str,schedule_id:str,body:ScheduleStateRequest,uid=Depends(current_user)):
    return automation_call(scheduling.set_paused,uid,tenant_id,schedule_id,body.paused)

@app.delete("/api/tenants/{tenant_id}/schedules/{schedule_id}")
def remove_schedule(tenant_id:str,schedule_id:str,uid=Depends(current_user)):
    return automation_call(scheduling.remove_schedule,uid,tenant_id,schedule_id)

@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/artifacts",status_code=201)
def create_artifact(tenant_id:str,plan_id:str,uid=Depends(current_user)):
    try:
        return artifacts.create(uid,tenant_id,plan_id)
    except PermissionError:
        raise HTTPException(403,"Artifact generation denied")
    except LookupError:
        raise HTTPException(404,"Approved plan not found")
    except Exception:
        raise HTTPException(502,"Artifact generation failed")

class SourceRevision(BaseModel):
    change_request: str = Field(min_length=1, max_length=2000)


@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/artifacts/{artifact_id}/revisions", status_code=201)
def revise_artifact(tenant_id: str, plan_id: str, artifact_id: str, body: SourceRevision, uid=Depends(current_user)):
    change = body.change_request.strip()
    if not change:
        raise HTTPException(422, "Describe the source change")
    try:
        return artifacts.create(uid, tenant_id, plan_id, base_id=artifact_id, change_request=change)
    except PermissionError:
        raise HTTPException(403, "Artifact generation denied")
    except LookupError:
        raise HTTPException(404, "Approved plan or source bundle not found")
    except ValueError as error:
        if str(error) == "Source bundle exceeds the revision context limit":
            raise HTTPException(422, str(error))
        raise HTTPException(502, "Source revision failed")
    except Exception:
        raise HTTPException(502, "Source revision failed")


@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/artifacts/{artifact_id}/restore", status_code=201)
def restore_artifact(tenant_id: str, plan_id: str, artifact_id: str, uid=Depends(current_user)):
    try:
        return artifacts.create(uid, tenant_id, plan_id, base_id=artifact_id, restore=True)
    except PermissionError:
        raise HTTPException(403, "Source restore denied")
    except LookupError:
        raise HTTPException(404, "Approved plan or source bundle not found")
    except ValueError:
        raise HTTPException(409, "Source bundle could not be restored")


@app.put("/api/tenants/{tenant_id}/plans/{plan_id}/artifacts/{artifact_id}/active-preview")
def activate_artifact_preview(tenant_id: str, plan_id: str, artifact_id: str, uid=Depends(current_user)):
    try:
        return artifacts.activate_preview(uid, tenant_id, plan_id, artifact_id)
    except PermissionError:
        raise HTTPException(403, "Preview activation denied")
    except LookupError:
        raise HTTPException(404, "Approved plan or source bundle not found")
    except ValueError as error:
        raise HTTPException(409, str(error))


@app.get("/api/tenants/{tenant_id}/artifacts/{artifact_id}")
def get_artifact(tenant_id:str,artifact_id:str,uid=Depends(current_user)):
    try:
        return artifacts.get(uid,tenant_id,artifact_id)
    except PermissionError:
        raise HTTPException(403,"Artifact access denied")
    except LookupError:
        raise HTTPException(404,"Artifact not found")
    except ValueError:
        raise HTTPException(409,"Artifact integrity check failed")

@app.get("/api/tenants/{tenant_id}/artifacts/{artifact_id}/archive")
def download_artifact(tenant_id: str, artifact_id: str, uid=Depends(current_user)):
    artifact = get_artifact(tenant_id, artifact_id, uid)
    return Response(
        artifacts.source_archive(artifact),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="aadhi-source.zip"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/tenants/{tenant_id}/artifacts")
def list_artifacts(tenant_id:str,uid=Depends(current_user)):
    try:
        return artifacts.list_artifacts(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Artifact access denied")

@app.post("/api/tenants/{tenant_id}/artifacts/{artifact_id}/validations", status_code=201)
def run_artifact_validation(tenant_id: str, artifact_id: str, uid=Depends(current_user)):
    try:
        return artifacts.run_static_validation(uid, tenant_id, artifact_id)
    except PermissionError:
        raise HTTPException(403, "Artifact validation denied")
    except LookupError:
        raise HTTPException(404, "Artifact not found")
    except ValueError:
        raise HTTPException(409, "Artifact integrity check failed")


@app.get("/api/tenants/{tenant_id}/artifacts/{artifact_id}/validations")
def validation_history(tenant_id:str,artifact_id:str,uid=Depends(current_user)):
    try:
        return artifacts.list_validations(uid,tenant_id,artifact_id)
    except PermissionError:
        raise HTTPException(403,"Artifact access denied")
    except LookupError:
        raise HTTPException(404,"Artifact not found")

@app.post("/api/tenants/{tenant_id}/browser/sessions",status_code=201)
def reserve_browser_session(tenant_id:str,uid=Depends(current_user)):
    return automation_call(browser_sessions.create,uid,tenant_id)

@app.get("/api/tenants/{tenant_id}/browser/sessions")
def browser_session_list(tenant_id:str,uid=Depends(current_user)):
    return automation_call(browser_sessions.list_sessions,uid,tenant_id)

@app.delete("/api/tenants/{tenant_id}/browser/sessions/{session_id}")
def close_browser_session(tenant_id:str,session_id:str,uid=Depends(current_user)):
    return automation_call(browser_sessions.close,uid,tenant_id,session_id)

@app.get("/api/tenants/{tenant_id}/browser/sessions/{session_id}/reports")
def browser_reports(tenant_id:str,session_id:str,uid=Depends(current_user)):
    return automation_call(browser_sessions.list_reports,uid,tenant_id,session_id)

class AssistantRequest(BaseModel):
    prompt: str = Field(min_length=1,max_length=4000)
    model: str | None = Field(default=None,max_length=200)

@app.get("/api/tenants/{tenant_id}/assistant")
def assistant_status(tenant_id:str,uid=Depends(current_user)):
    automation_call(assistant.authorize,uid,tenant_id)
    return {"enabled":assistant.enabled(),"scope":"text_only","models":ai_gateway.available_models() if assistant.enabled() else []}

@app.post("/api/tenants/{tenant_id}/assistant")
def assistant_ask(tenant_id:str,body:AssistantRequest,uid=Depends(current_user)):
    try:
        return assistant.ask(uid,tenant_id,body.prompt,body.model)
    except PermissionError:
        raise HTTPException(403,"Assistant access denied")
    except RuntimeError:
        raise HTTPException(503,"Assistant unavailable")
    except Exception:
        raise HTTPException(502,"Model request failed")

@app.get("/api/tenants/{tenant_id}/control-summary")
def customer_control_summary(tenant_id:str,uid=Depends(current_user)):
    return automation_call(control_tower.summary,uid,tenant_id)

class ErpDataset(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    data: dict

class ErpRequisitions(BaseModel):
    skus: list[str] = Field(min_length=1, max_length=100)

def erp_call(fn,*args):
    try:
        return fn(*args)
    except PermissionError:
        raise HTTPException(403,"Access denied")
    except LookupError as exc:
        raise HTTPException(404,str(exc))
    except ValueError as exc:
        raise HTTPException(422,str(exc))

@app.get("/api/tenants/{tenant_id}/erp/datasets")
def erp_datasets(tenant_id:str,uid=Depends(current_user)):
    return erp_call(erp_agent.list_datasets,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/erp/datasets",status_code=201)
def erp_import(tenant_id:str,body:ErpDataset,uid=Depends(current_user)):
    return erp_call(erp_agent.save_dataset,uid,tenant_id,body.name,body.data,"import")

@app.post("/api/tenants/{tenant_id}/erp/datasets/sample",status_code=201)
def erp_sample_dataset(tenant_id:str,uid=Depends(current_user)):
    return erp_call(erp_agent.save_dataset,uid,tenant_id,"Sample company: Shakti Precision Components",erp_sample.sample_dataset(),"sample")

@app.get("/api/tenants/{tenant_id}/erp/datasets/{dataset_id}")
def erp_dataset(tenant_id:str,dataset_id:str,uid=Depends(current_user)):
    return erp_call(erp_agent.get_dataset,uid,tenant_id,dataset_id)

@app.get("/api/tenants/{tenant_id}/erp/requisitions")
def erp_requisitions(tenant_id:str,uid=Depends(current_user)):
    return erp_call(erp_agent.list_requisitions,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/erp/runs/{run_id}/requisitions",status_code=201)
def erp_approve_requisitions(tenant_id:str,run_id:str,body:ErpRequisitions,uid=Depends(current_user)):
    return erp_call(erp_agent.approve_requisitions,uid,tenant_id,run_id,body.skus)

@app.get("/api/tenants/{tenant_id}/runs/{run_id}")
def get_run(tenant_id:str,run_id:str,uid=Depends(current_user)):
    return erp_call(runtime.get_run,uid,tenant_id,run_id)

class SitePublish(BaseModel):
    artifact_id: str = Field(min_length=1, max_length=64)
    slug: str = Field(min_length=3, max_length=40)

@app.get("/api/tenants/{tenant_id}/sites")
def list_sites(tenant_id:str,uid=Depends(current_user)):
    return erp_call(sites.list_sites,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/sites",status_code=201)
def publish_site(tenant_id:str,body:SitePublish,uid=Depends(current_user)):
    try:
        return erp_call(sites.publish,uid,tenant_id,body.artifact_id,body.slug)
    except FileExistsError as exc:
        raise HTTPException(409,str(exc))

@app.delete("/api/tenants/{tenant_id}/sites/{slug}")
def unpublish_site(tenant_id:str,slug:str,uid=Depends(current_user)):
    return erp_call(sites.unpublish,uid,tenant_id,slug)

@app.post("/api/tenants/{tenant_id}/artifacts/{artifact_id}/preview-token")
def site_preview_token(tenant_id:str,artifact_id:str,uid=Depends(current_user)):
    return erp_call(sites.preview_token,uid,tenant_id,artifact_id)

@app.get("/api/sites/config")
def sites_config():
    domain=os.environ.get("AADHI_SITES_DOMAIN","").strip().lower()
    return {"subdomain":domain or None}

@app.get("/sites/{slug}",include_in_schema=False)
def site_root(slug:str):
    return RedirectResponse(f"/sites/{slug}/",status_code=308)

@app.get("/sites/{slug}/{path:path}",include_in_schema=False)
def site_page(slug:str,path:str):
    return _site_response(lambda: sites.site_file(slug,path))

@app.get("/preview/{tenant_id}/{token}/{path:path}",include_in_schema=False)
def site_preview(tenant_id:str,token:str,path:str):
    return _site_response(lambda: sites.preview_file(tenant_id,token,path))

class AccessRequest(BaseModel):
    kind: str = Field(default="demo", max_length=20)
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    company: str = Field(min_length=1, max_length=160)
    interest: str = Field(default="", max_length=80)
    message: str = Field(default="", max_length=2000)
    website: str = Field(default="", max_length=200)

@app.get("/api/marketplace/packages")
def marketplace_catalogue():
    return marketplace.catalogue()

@app.get("/api/marketplace/packages/{package_id}")
def marketplace_package(package_id:str):
    return erp_call(marketplace.package,package_id)

@app.get("/api/tenants/{tenant_id}/marketplace/installs")
def marketplace_installs(tenant_id:str,uid=Depends(current_user)):
    return erp_call(marketplace.installed,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/marketplace/installs/{package_id}",status_code=201)
def marketplace_install(tenant_id:str,package_id:str,uid=Depends(current_user)):
    return erp_call(marketplace.install,uid,tenant_id,package_id)

@app.delete("/api/tenants/{tenant_id}/marketplace/installs/{package_id}")
def marketplace_uninstall(tenant_id:str,package_id:str,uid=Depends(current_user)):
    return erp_call(marketplace.uninstall,uid,tenant_id,package_id)

@app.get("/api/tenants/{tenant_id}/access-requests")
def access_requests(tenant_id:str,uid=Depends(current_user)):
    return erp_call(marketplace.list_requests,uid,tenant_id)

@app.post("/api/access-requests",status_code=201)
def create_access_request(body:AccessRequest,request:Request):
    client = request.headers.get("x-real-ip") or (request.client.host if request.client else "anonymous")
    try:
        return marketplace.request_access(body.model_dump(),client)
    except OverflowError as exc:
        raise HTTPException(429,str(exc))
    except LookupError as exc:
        raise HTTPException(404,str(exc))
    except ValueError as exc:
        raise HTTPException(422,str(exc))

@app.get("/",include_in_schema=False)
def public_home(request:Request):
    if _is_shop_host(request):
        return FileResponse(ROOT / "apps/workspace/public/marketplace.html")
    return FileResponse(ROOT / "apps/workspace/public/home.html")

@app.get("/shop",include_in_schema=False)
def public_shop():
    return FileResponse(ROOT / "apps/workspace/public/marketplace.html")

@app.get("/privacy",include_in_schema=False)
@app.get("/terms",include_in_schema=False)
def legal_page():
    return FileResponse(ROOT / "apps/workspace/public/legal.html")

@app.get("/overview",include_in_schema=False)
@app.get("/marketplace",include_in_schema=False)
@app.get("/builder",include_in_schema=False)
@app.get("/erp",include_in_schema=False)
@app.get("/ai-hub",include_in_schema=False)
@app.get("/app",include_in_schema=False)
@app.get("/control-tower",include_in_schema=False)
@app.get("/automation",include_in_schema=False)
@app.get("/factory",include_in_schema=False)
@app.get("/settings",include_in_schema=False)
@app.get("/workspace",include_in_schema=False)
@app.get("/agents",include_in_schema=False)
@app.get("/browser",include_in_schema=False)
@app.get("/tasks",include_in_schema=False)
@app.get("/runs",include_in_schema=False)
@app.get("/applications",include_in_schema=False)
@app.get("/team",include_in_schema=False)
def workspace_page():
    return FileResponse(ROOT / "apps/workspace/index.html")

@app.get("/agents/{agent_id:int}",include_in_schema=False)
def agent_detail_page(agent_id:int):
    if not any(agent["id"] == agent_id for agent in agents()):
        raise HTTPException(404,"Agent role not found")
    return workspace_page()

app.mount("/",StaticFiles(directory=ROOT / "apps/workspace",html=True),name="workspace")
