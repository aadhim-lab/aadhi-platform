from typing import Literal
from contextlib import asynccontextmanager
from pathlib import Path
import json
import sqlite3
from fastapi import BackgroundTasks, FastAPI, Depends, HTTPException, Response, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse, StreamingResponse
from typing import Any
import os
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from . import identity, jobs, storage, plans, runtime, scheduling, artifacts, browser_sessions, assistant, ai_gateway, ai_sources, ai_search, control_tower, erp_agent, erp_sample, sites, marketplace, connectors, mcp_server, agent_tower, agent_builder, notifications, agent_actions, platform_views, ai_plans, agent_hosts, task_center, builder_apps, connector_http, accounts, billing, mailer, ai_compat, helpers, support, followups, app_agent, orchestration
from .ai_providers import ProviderError
from . import videos, social, web_assets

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
    connectors.initialize()
    mcp_server.initialize()
    agent_builder.initialize()
    notifications.initialize()
    ai_plans.initialize()
    agent_actions.initialize()
    followups.initialize()
    app_agent.initialize()
    orchestration.initialize()
    agent_hosts.initialize()
    mailer.initialize()
    from . import email_delivery; email_delivery.initialize()
    accounts.initialize()
    billing.initialize()
    support.initialize()
    videos.initialize()
    social.initialize()
    yield

app = FastAPI(title="AADHI Foundation", version="0.2.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)  # lists and pages; live streams are left alone
bearer = HTTPBearer(auto_error=False)

def _site_host(request):
    domain = os.environ.get("AADHI_SITES_DOMAIN", "").strip().lower()
    host = request.headers.get("host", "").split(":")[0].lower()
    if domain and host.endswith("." + domain):
        label = host[:-len(domain) - 1]
        if "." not in label and label not in sites.RESERVED:
            return label
    return None

def _agent_host(request):
    """The agent address label (e.g. acme-erp) when the request is for one, else None."""
    domain = os.environ.get("AADHI_SITES_DOMAIN", "").strip().lower()
    host = request.headers.get("host", "").split(":")[0].lower()
    if domain and host.endswith("." + domain):
        label = host[:-len(domain) - 1]
        if "." not in label and agent_hosts.label_in_use(label):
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

_TENANT_WRITE = __import__("re").compile(r"^/api/tenants/([^/]+)(/.*)?$")
_ALWAYS_WRITABLE = ("/billing", "/notifications/read")

def _account_guard(request):
    """Workspace-wide write rules: read-only roles, unverified email, and lapsed trials or plans.
    Reads stay open so people can see their data and pay."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    match = _TENANT_WRITE.match(request.url.path)
    if not match:
        return None
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    uid = identity.authenticate(header[7:].strip())
    if not uid:
        return None
    tenant, rest = match.group(1), match.group(2) or ""
    if rest.startswith(_ALWAYS_WRITABLE):
        return None
    accounts.ensure_ready()
    with storage.connection() as db:
        row = db.execute("SELECT role FROM memberships WHERE user_id=? AND tenant_id=?", (uid, tenant)).fetchone()
    if not row:
        return None  # the endpoint answers 403 itself
    if not identity.can(row["role"], "write") and not rest.startswith("/assistant"):
        return JSONResponse({"detail": "Your role in this organization is read-only", "code": "read_only_role"}, status_code=403)
    unconfirmed = accounts.needs_confirmed_email(uid, tenant, rest)
    if unconfirmed:
        return JSONResponse({"detail": unconfirmed, "code": "email_unverified"}, status_code=403)
    if not accounts.writable(tenant):
        return JSONResponse({"detail": "This workspace is read-only because the trial or plan has ended. Request a quote on the Plan & billing page to continue.", "code": "subscription_expired"}, status_code=402)
    return None

def _app_host(request):
    hosts = os.environ.get("AADHI_APP_HOSTS", "aadhi.online,www.aadhi.online")
    return _host(request) in {h.strip().lower() for h in hosts.split(",") if h.strip()}

@app.middleware("http")
async def account_guard(request, call_next):
    blocked = _account_guard(request)
    if blocked is not None:
        blocked.headers["Cache-Control"] = "no-store"
        return blocked
    return await call_next(request)

@app.middleware("http")
async def security_headers(request, call_next):
    if not agent_hosts.enabled() and agent_hosts.public_url():
        label = _agent_host(request)
        if label:
            # Agent subdomains are retired: send old bookmarks to the agent's page in the workspace.
            found = agent_hosts.resolve(label)
            target = agent_hosts.public_url() + (found["path"] if found else "/workspace")
            return RedirectResponse(target, status_code=301)
    slug = _site_host(request)
    if slug and agent_hosts.label_in_use(slug):
        slug = None  # an agent address: served by the workspace itself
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
    tenant_name: str | None = Field(default=None, max_length=120)
    accept_terms: bool | None = None
    invite_code: str | None = Field(default=None, min_length=43, max_length=64)

class Draft(BaseModel):
    description: str = Field(min_length=1, max_length=10000)
    source: str = Field(default="tasks", pattern=r"^(tasks|erp|builder|agent)$")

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
def register(body: Registration, tasks: BackgroundTasks):
    if body.accept_terms is False:
        raise HTTPException(400,"Accept the terms of service and privacy policy to create an account")
    terms=accounts.TERMS_VERSION if body.accept_terms else None
    try:
        if body.invite_code:
            # Joining a team: no new organization; the invitation proves the email address.
            invite=identity.peek_invitation(body.invite_code)
            if invite["email"]!=body.email.strip().lower():
                raise HTTPException(409,"This invitation was sent to a different email address")
            created=identity.register(body.email,body.password,None,accepted_terms=terms,create_tenant=False)
            accounts.on_registered(created["user_id"],None,body.email,later=tasks.add_task)
            joined=identity.accept_invitation(created["user_id"],body.invite_code)
            return {"user_id":created["user_id"],"tenant_id":joined["tenant_id"],"email_verified":True}
        # The company name can wait: without one, the workspace is named after the person's address.
        name=(body.tenant_name or "").strip() or body.email.split("@")[0].strip()[:120]
        created=identity.register(body.email,body.password,name,accepted_terms=terms)
        accounts.on_registered(created["user_id"],created["tenant_id"],body.email,later=tasks.add_task)
        return {**created,"email_verified":accounts.is_verified(created["user_id"])}
    except LookupError as exc:
        raise HTTPException(404,str(exc))
    except ValueError as exc:
        raise HTTPException(400,str(exc))
    except sqlite3.IntegrityError:
        raise HTTPException(409,"We could not create this account. If you already use Aadhi with this email, sign in or choose \"Forgot password?\".")

@app.post("/api/login")
def login(body: Credentials, response: Response):
    response.headers["Cache-Control"]="no-store"
    try:
        token=identity.login(body.email,body.password)
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    if not token:
        raise HTTPException(401,"Invalid credentials")
    return {"access_token":token,"token_type":"bearer","expires_in":identity.session_idle_seconds()}

@app.get("/api/session")
def session_status(auth: HTTPAuthorizationCredentials = Depends(bearer), uid=Depends(current_user)):
    return identity.session_info(auth.credentials)

@app.post("/api/session/refresh")
def session_refresh(response: Response, auth: HTTPAuthorizationCredentials = Depends(bearer), uid=Depends(current_user)):
    """Keep a session alive (any authenticated request also does). The token stays the same."""
    response.headers["Cache-Control"]="no-store"
    info=identity.session_info(auth.credentials)
    return {"access_token":auth.credentials,"token_type":"bearer",**info}

class VerifyEmail(BaseModel):
    token: str = Field(min_length=20, max_length=128)

@app.post("/api/verify-email")
def verify_email(body: VerifyEmail):
    try:
        return {"verified":accounts.verify_email(body.token)["verified"]}
    except LookupError as exc:
        raise HTTPException(404,str(exc))

@app.post("/api/verify-email/resend")
def resend_verification(uid=Depends(current_user)):
    try:
        return accounts.send_verification(uid)
    except OverflowError as exc:
        raise HTTPException(429,str(exc))

@app.post("/api/terms/accept")
def accept_terms(uid=Depends(current_user)):
    return accounts.accept_terms(uid)

class InvitationCode(BaseModel):
    code: str = Field(min_length=43,max_length=64)

@app.post("/api/invitations/peek")
def peek_invitation(body: InvitationCode):
    try:
        return identity.peek_invitation(body.code)
    except LookupError as exc:
        raise HTTPException(404,str(exc))

@app.post("/api/logout",status_code=204)
def logout(auth: HTTPAuthorizationCredentials = Depends(bearer), uid=Depends(current_user)):
    identity.logout(auth.credentials)
    return Response(status_code=204)

@app.get("/api/me")
def me(uid=Depends(current_user)):
    accounts.start_waiting_trials(uid)
    with storage.connection() as db:
        rows=[dict(row) for row in db.execute("SELECT t.id,t.name,m.role FROM tenants t JOIN memberships m ON t.id=m.tenant_id WHERE m.user_id=?",(uid,))]
    details={}
    for row in rows:
        sub=accounts.describe(row["id"])
        details[row["id"]]={"permissions":sorted(identity.PERMISSIONS.get(row["role"],())),
            "subscription":{k:sub.get(k) for k in ("plan","status","ends_at","days_left","read_only","reset_on")},
            "confirm_email_by":accounts.confirm_by(row["id"]),
            "environment":accounts.environment(row["id"])["environment"]}
    profile=accounts.profile(uid)
    if profile.get("platform_admin"):
        profile["mail_failing"]=mailer.failing()
    return {"user_id":uid,**profile,"tenants":rows,"organizations":details}

@app.get("/api/tenants/{tenant_id}/members")
def organization_members(tenant_id:str,uid=Depends(current_user)):
    try:
        return identity.list_members(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Team access denied")

class MemberRoleChange(BaseModel):
    email: str = Field(min_length=3,max_length=254)
    role: Literal["member","admin","billing","viewer"]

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
    role: Literal["admin","member","billing","viewer"] = "member"

class TeammateEmail(BaseModel):
    email: str = Field(min_length=3,max_length=254)

@app.post("/api/tenants/{tenant_id}/members/remove",status_code=204)
def remove_member(tenant_id:str,body:TeammateEmail,uid=Depends(current_user)):
    try:
        identity.remove_member(uid,tenant_id,body.email)
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    except LookupError:
        raise HTTPException(404,"Team member not found")
    return Response(status_code=204)

@app.post("/api/tenants/{tenant_id}/owner",status_code=204)
def transfer_owner(tenant_id:str,body:TeammateEmail,uid=Depends(current_user)):
    try:
        identity.transfer_ownership(uid,tenant_id,body.email)
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    except LookupError:
        raise HTTPException(404,"Team member not found")
    return Response(status_code=204)

@app.get("/api/roles")
def roles():
    return {"roles":[{"id":r,"permissions":sorted(identity.PERMISSIONS[r])} for r in identity.ROLES],"invitable":identity.INVITABLE}

class RedeemInvitation(BaseModel):
    code: str = Field(min_length=43,max_length=64)

@app.post("/api/tenants/{tenant_id}/invitations",status_code=201)
def invite_teammate(tenant_id:str,body:InviteTeammate,uid=Depends(current_user)):
    try:
        invitation=identity.create_invitation(uid,tenant_id,body.email,body.role)
    except PermissionError:
        raise HTTPException(403,"Invitation creation denied")
    except ValueError as exc:
        raise HTTPException(409,str(exc))
    with storage.connection() as db:
        org=db.execute("SELECT name FROM tenants WHERE id=?",(tenant_id,)).fetchone()["name"]
        inviter=db.execute("SELECT email FROM users WHERE id=?",(uid,)).fetchone()["email"]
    link=f"{mailer.public_url()}/workspace?invite={invitation['code']}"
    delivery=mailer.send(body.email.strip().lower(),f"{inviter} invited you to {org} on Aadhi","Join your team on Aadhi",[
        f"<b>{inviter}</b> invited you to join <b>{org}</b> as <b>{invitation['role']}</b>.",
        f"Open the link to sign in or create your account with this email address. The invitation works for {identity.invitation_seconds()//86400} days and only once.",
    ],("Accept invitation",link),kind="invitation",tenant=tenant_id)
    return {**invitation,"link":link,"email_sent":delivery=="sent"}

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
def list_jobs(tenant_id:str,source:str="tasks",uid=Depends(current_user)):
    if source not in ("all",)+jobs.SOURCES:
        raise HTTPException(422,"Unknown source")
    try:
        return jobs.list_jobs(uid,tenant_id,source=source)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")

@app.post("/api/tenants/{tenant_id}/jobs",status_code=201)
def create_job(tenant_id:str,body:Draft,uid=Depends(current_user)):
    try:
        return {"id":jobs.create_draft(uid,tenant_id,body.description,source=body.source),"status":"draft"}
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
    except ValueError as exc:
        if body:
            message=str(exc)
            friendly=message if message.startswith(("Give ","Selected agent")) else "This agent needs structured input. Use the sample format shown, or describe the request in plain words."
            raise HTTPException(422,friendly)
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
    interval_seconds: int | None = Field(default=None,ge=300,le=2592000)
    cadence: dict | None = None
    label: str | None = Field(default=None,max_length=200)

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
    if body.interval_seconds is None and body.cadence is None:
        raise HTTPException(422,"Choose when the task should run")
    try:
        return scheduling.schedule(uid,tenant_id,plan_id,body.interval_seconds,body.cadence,body.label)
    except PermissionError:
        raise HTTPException(403,"Only owners and admins can schedule tasks, and not while the organization is stopped")
    except ValueError as exc:
        raise HTTPException(409 if "plan" in str(exc).lower() else 422,str(exc))

@app.post("/api/tenants/{tenant_id}/schedules/{schedule_id}/run",status_code=202)
def run_schedule_now(tenant_id:str,schedule_id:str,uid=Depends(current_user)):
    try:
        return scheduling.run_now(uid,tenant_id,schedule_id)
    except PermissionError:
        raise HTTPException(403,"Only owners and admins can start runs, and not while the organization is stopped")
    except LookupError:
        raise HTTPException(404,"Schedule not found")
    except ValueError as exc:
        raise HTTPException(409,str(exc))

@app.get("/api/tenants/{tenant_id}/tasks")
def task_overview(tenant_id:str,archived:bool=False,uid=Depends(current_user)):
    try:
        return task_center.overview(uid,tenant_id,include_archived=archived)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")

@app.get("/api/tenants/{tenant_id}/tasks/{job_id}")
def task_detail(tenant_id:str,job_id:str,uid=Depends(current_user)):
    try:
        return task_center.detail(uid,tenant_id,job_id)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")
    except LookupError:
        raise HTTPException(404,"Task not found")

@app.post("/api/tenants/{tenant_id}/tasks/{job_id}/runs",status_code=202)
def task_rerun(tenant_id:str,job_id:str,uid=Depends(current_user)):
    try:
        return task_center.rerun(uid,tenant_id,job_id)
    except PermissionError:
        raise HTTPException(403,"Only owners and admins can run tasks, and not while the organization is stopped")
    except LookupError:
        raise HTTPException(404,"Task not found")
    except ValueError as exc:
        raise HTTPException(409,str(exc))

class TaskArchive(BaseModel):
    archived: bool = True

@app.post("/api/tenants/{tenant_id}/tasks/{job_id}/archive")
def task_archive(tenant_id:str,job_id:str,body:TaskArchive,uid=Depends(current_user)):
    try:
        return task_center.archive(uid,tenant_id,job_id,body.archived)
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    except LookupError:
        raise HTTPException(404,"Task not found")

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

class BuildRequest(BaseModel):
    base_id: str | None = Field(default=None, max_length=64)
    change_request: str | None = Field(default=None, max_length=2000)


@app.post("/api/tenants/{tenant_id}/plans/{plan_id}/builds", status_code=202)
def start_build(tenant_id: str, plan_id: str, body: BuildRequest | None = None, uid=Depends(current_user)):
    body = body or BuildRequest()
    change = (body.change_request or "").strip() or None
    if (body.base_id is None) != (change is None):
        raise HTTPException(422, "A change needs both the source version and the change request")
    try:
        return artifacts.start_build(uid, tenant_id, plan_id, base_id=body.base_id, change_request=change)
    except PermissionError:
        raise HTTPException(403, "Artifact generation denied")
    except LookupError:
        raise HTTPException(404, "Approved plan not found")


@app.get("/api/tenants/{tenant_id}/builder/apps")
def builder_app_list(tenant_id:str,uid=Depends(current_user)):
    try:
        return builder_apps.list_apps(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")

@app.delete("/api/tenants/{tenant_id}/builder/apps/{plan_id}")
def builder_app_remove(tenant_id:str,plan_id:str,uid=Depends(current_user)):
    try:
        return builder_apps.archive(uid,tenant_id,plan_id)
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    except LookupError:
        raise HTTPException(404,"App not found")
    except ValueError as exc:
        raise HTTPException(409,str(exc))

@app.get("/api/tenants/{tenant_id}/github/connections")
def github_connections(tenant_id:str,uid=Depends(current_user)):
    try:
        return builder_apps.github_connections(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")

class GithubPush(BaseModel):
    connector_id: str = Field(min_length=1,max_length=64)
    repo: str = Field(min_length=3,max_length=140)
    branch: str = Field(default="main",min_length=1,max_length=100)
    message: str | None = Field(default=None,max_length=500)
    private: bool = True
    create: bool = True

@app.post("/api/tenants/{tenant_id}/artifacts/{artifact_id}/github")
def push_github(tenant_id:str,artifact_id:str,body:GithubPush,uid=Depends(current_user)):
    try:
        return builder_apps.push_to_github(uid,tenant_id,artifact_id,body.connector_id,body.repo.strip(),body.branch.strip(),body.message,body.private,body.create)
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    except LookupError as exc:
        raise HTTPException(404,str(exc))
    except (ValueError,connector_http.EgressError) as exc:
        raise HTTPException(422,str(exc))
    except ConnectionError:
        raise HTTPException(502,"GitHub could not be reached")

@app.get("/api/tenants/{tenant_id}/builds/{build_id}")
def get_build(tenant_id: str, build_id: str, uid=Depends(current_user)):
    try:
        return artifacts.build_status(uid, tenant_id, build_id)
    except PermissionError:
        raise HTTPException(403, "Access denied")
    except LookupError:
        raise HTTPException(404, "Build not found")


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

class ChatTurn(BaseModel):
    role: Literal["user","assistant"]
    content: str = Field(max_length=32000)

class AssistantRequest(BaseModel):
    prompt: str = Field(min_length=1,max_length=32000)
    model: str | None = Field(default=None,max_length=200)
    messages: list[ChatTurn] | None = Field(default=None,max_length=200)
    file_ids: list[str] | None = Field(default=None,max_length=10)
    urls: list[str] | None = Field(default=None,max_length=5)
    web: Literal["auto","on","off"] = "auto"
    safe: Literal["strict","moderate"] = "strict"
    deep: bool = False

class UploadRequest(BaseModel):
    name: str = Field(min_length=1,max_length=200)
    data_base64: str = Field(min_length=1,max_length=21_000_000)

class FetchRequest(BaseModel):
    url: str = Field(min_length=8,max_length=4096)

def _chat_kwargs(body):
    return {"prompt":body.prompt,"messages":[m.model_dump() for m in body.messages or []],"mode":body.model or None,
            "file_ids":body.file_ids,"urls":body.urls,"web":body.web,"safe":body.safe,"deep":body.deep}

def _legacy_model(body):
    """Requests from older clients that name one local model keep the original single-turn path."""
    plain=not (body.messages or body.file_ids or body.urls or body.deep or body.web!="auto")
    return plain and body.model is not None and body.model in ai_gateway.available_models() and body.model not in ai_gateway.ROUTER_MODES

def _assistant_error(exc):
    if isinstance(exc,accounts.PlanEnded):
        return HTTPException(402,str(exc))
    if isinstance(exc,PermissionError):
        return HTTPException(403,"Assistant access denied")
    if isinstance(exc,(ai_sources.SourceError,ai_search.SearchError)):
        return HTTPException(422,str(exc))
    if isinstance(exc,ValueError):
        return HTTPException(422,str(exc) or "Invalid assistant request")
    if isinstance(exc,RuntimeError):
        message=str(exc)
        if "quota" in message:
            return HTTPException(429,"Daily AI quota reached. It resets at midnight UTC.")
        if "busy" in message:
            return HTTPException(503,"Aadhi AI is handling many requests. Try again in a few seconds.",headers={"Retry-After":"5"})
        return HTTPException(503,"AI assistant is disabled by the administrator" if "disabled" in message else "AI assistant unavailable")
    if isinstance(exc,ProviderError):
        return HTTPException(503,"All AI models are unavailable right now. Try again in a moment.",headers={"Retry-After":"10"})
    return HTTPException(502,"Model request failed")

class PlanRequest(BaseModel):
    plan: str = Field(pattern="^(pro|enterprise)$")
    note: str = Field(default="", max_length=1000)

@app.get("/api/tenants/{tenant_id}/ai-plan")
def ai_plan(tenant_id:str,uid=Depends(current_user)):
    try:
        return ai_plans.overview(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Access denied")

class AiSettings(BaseModel):
    mode: Literal["auto","aadhi","claude","openai","deepseek","ollama_cloud","local"] | None = None
    allow_cloud: bool | None = None

@app.put("/api/tenants/{tenant_id}/ai-plan/settings")
def ai_plan_settings(tenant_id:str,body:AiSettings,uid=Depends(current_user)):
    try:
        return ai_plans.set_settings(uid,tenant_id,body.mode,body.allow_cloud)
    except PermissionError as exc:
        raise HTTPException(403,str(exc))
    except ValueError as exc:
        raise HTTPException(422,str(exc))

@app.post("/api/tenants/{tenant_id}/ai-plan/requests",status_code=201)
def ai_plan_request(tenant_id:str,body:PlanRequest,uid=Depends(current_user)):
    try:
        return ai_plans.request_upgrade(uid,tenant_id,body.plan,body.note)
    except PermissionError:
        raise HTTPException(403,"Only an owner or admin can change the plan")
    except ValueError as exc:
        raise HTTPException(422,str(exc))

class WorkspaceHandle(BaseModel):
    handle: str = Field(min_length=3, max_length=24)

@app.get("/api/agent-host")
def agent_host_lookup(request:Request, auth: HTTPAuthorizationCredentials = Depends(bearer)):
    label = _agent_host(request) or request.query_params.get("label")
    uid = identity.authenticate(auth.credentials) if auth else None
    found = agent_hosts.resolve(label, uid) if label else None
    if not found:
        raise HTTPException(404, "No agent at this address")
    return found

class HandoffRequest(BaseModel):
    host: str = Field(min_length=3, max_length=253)

class HandoffRedeem(BaseModel):
    code: str = Field(min_length=20, max_length=100)

@app.post("/api/session/handoff")
def session_handoff(body:HandoffRequest, response:Response, auth: HTTPAuthorizationCredentials = Depends(bearer), uid=Depends(current_user)):
    response.headers["Cache-Control"]="no-store"
    try:
        return agent_hosts.create_handoff(auth.credentials, uid, body.host)
    except (ValueError, LookupError):
        raise HTTPException(404,"Unknown agent address")
    except PermissionError:
        raise HTTPException(403,"Not a member of this workspace")

@app.post("/api/session/handoff/redeem")
def session_handoff_redeem(body:HandoffRedeem, request:Request, response:Response):
    response.headers["Cache-Control"]="no-store"
    try:
        return agent_hosts.redeem_handoff(body.code, _agent_host(request) or "")
    except PermissionError as exc:
        raise HTTPException(401,str(exc))

@app.get("/api/tenants/{tenant_id}/agent-hosts/{label}/summary")
def agent_host_summary(tenant_id:str,label:str,uid=Depends(current_user)):
    try:
        return agent_hosts.summary(uid,tenant_id,label,platform_views.activity(uid,tenant_id,_agent_names()))
    except PermissionError:
        raise HTTPException(403,"Tenant access denied")
    except LookupError:
        raise HTTPException(404,"Unknown agent address")

@app.get("/api/tenants/{tenant_id}/agent-hosts")
def agent_host_list(tenant_id:str,uid=Depends(current_user)):
    try:
        return agent_hosts.list_hosts(uid,tenant_id)
    except PermissionError:
        raise HTTPException(403,"Access denied")

@app.put("/api/tenants/{tenant_id}/agent-hosts/workspace")
def agent_host_rename(tenant_id:str,body:WorkspaceHandle,uid=Depends(current_user)):
    try:
        return agent_hosts.set_handle(uid,tenant_id,body.handle)
    except PermissionError as exc:
        raise HTTPException(403,str(exc) or "Access denied")
    except FileExistsError as exc:
        raise HTTPException(409,str(exc))
    except ValueError as exc:
        raise HTTPException(422,str(exc))

@app.get("/api/tenants/{tenant_id}/assistant")
def assistant_status(tenant_id:str,uid=Depends(current_user)):
    automation_call(assistant.authorize,uid,tenant_id)
    if not assistant.enabled():
        return {"enabled":False,"scope":"text_only","models":[]}
    info=assistant.status(tenant_id)
    modes=[m["id"] for m in info["modes"]]
    return {"enabled":True,"scope":"text_only","models":list(dict.fromkeys(modes+ai_gateway.available_models())),"default_model":info["default_mode"],**info}

@app.post("/api/tenants/{tenant_id}/assistant")
def assistant_ask(tenant_id:str,body:AssistantRequest,uid=Depends(current_user)):
    try:
        if _legacy_model(body):
            return assistant.ask(uid,tenant_id,body.prompt,body.model)
        return assistant.chat(uid,tenant_id,**_chat_kwargs(body))
    except Exception as exc:
        raise _assistant_error(exc)

@app.post("/api/tenants/{tenant_id}/assistant/stream")
def assistant_stream(tenant_id:str,body:AssistantRequest,uid=Depends(current_user)):
    """Server-sent events: sources, route (which model answers), text deltas, done or error."""
    try:
        events=assistant.chat_events(uid,tenant_id,**_chat_kwargs(body))
    except Exception as exc:
        raise _assistant_error(exc)
    def sse():
        try:
            for event in events:
                yield "data: "+json.dumps(event,ensure_ascii=False)+"\n\n"
        except Exception as exc:
            error=_assistant_error(exc)
            yield "data: "+json.dumps({"type":"error","status":error.status_code,"message":error.detail})+"\n\n"
    return StreamingResponse(sse(),media_type="text/event-stream",headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})

@app.post("/api/tenants/{tenant_id}/assistant/files")
def assistant_upload(tenant_id:str,body:UploadRequest,uid=Depends(current_user)):
    try:
        assistant.authorize(uid,tenant_id)
        return ai_sources.save_upload(uid,tenant_id,body.name,body.data_base64)
    except Exception as exc:
        raise _assistant_error(exc)

@app.post("/api/tenants/{tenant_id}/assistant/fetch")
def assistant_fetch(tenant_id:str,body:FetchRequest,uid=Depends(current_user)):
    try:
        assistant.authorize(uid,tenant_id)
        page=ai_sources.fetch_url(body.url)
        return {"url":page["url"],"title":page["title"],"chars":len(page["text"]),"preview":page["text"][:600],"truncated":page["truncated"]}
    except Exception as exc:
        raise _assistant_error(exc)

@app.get("/api/tenants/{tenant_id}/search")
def tenant_search(tenant_id:str,q:str,safe:Literal["strict","moderate"]="strict",limit:int=10,uid=Depends(current_user)):
    try:
        assistant.authorize(uid,tenant_id)
        return {"query":q,"backend":ai_search.backend(),"safe":safe,"results":ai_search.search(q,safe=safe,limit=limit)}
    except Exception as exc:
        raise _assistant_error(exc)

@app.get("/api/tenants/{tenant_id}/control-summary")
def customer_control_summary(tenant_id:str,uid=Depends(current_user)):
    return automation_call(control_tower.summary,uid,tenant_id)

@app.get("/chat",include_in_schema=False)
@app.get("/search",include_in_schema=False)
def chat_page():
    return FileResponse(ROOT / "apps/workspace/public/chat.html")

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

def _agent_names():
    return {str(a["id"]): a["name"] for a in agents()}


def _views_call(fn, *args):
    try:
        return fn(*args)
    except PermissionError as exc:
        raise HTTPException(403, str(exc) or "Access denied")
    except LookupError as exc:
        raise HTTPException(404, str(exc) or "Not found")
    except OverflowError as exc:
        raise HTTPException(429, str(exc))
    except connectors.Busy as exc:
        raise HTTPException(429, str(exc))
    except connectors.ConnectorError as exc:
        raise HTTPException(502, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc) or "Invalid request")


@app.get("/api/tenants/{tenant_id}/activity")
def tenant_activity(tenant_id: str, uid=Depends(current_user)):
    return _views_call(platform_views.activity, uid, tenant_id, _agent_names())


@app.get("/api/tenants/{tenant_id}/approvals")
def tenant_approvals(tenant_id: str, uid=Depends(current_user)):
    return _views_call(platform_views.approvals, uid, tenant_id, _agent_names())


class ApprovalDecision(BaseModel):
    approve: bool
    always: bool = False


@app.post("/api/tenants/{tenant_id}/approvals/{kind}/{item_id}")
def decide_approval(tenant_id: str, kind: str, item_id: str, body: ApprovalDecision, uid=Depends(current_user)):
    if kind not in ("plan", "agent_run", "action", "social"):
        raise HTTPException(404, "Unknown approval type")
    return _views_call(platform_views.decide, uid, tenant_id, kind, item_id, body.approve, body.always)


@app.get("/api/tenants/{tenant_id}/notifications")
def list_notifications(tenant_id: str, uid=Depends(current_user)):
    return _views_call(notifications.list_for, uid, tenant_id)


@app.post("/api/tenants/{tenant_id}/notifications/read")
def read_notifications(tenant_id: str, uid=Depends(current_user)):
    return _views_call(notifications.mark_read, uid, tenant_id)


@app.get("/api/agent-use-cases")
def agent_use_cases():
    from . import use_cases
    return use_cases.catalogue()


@app.get("/api/tenants/{tenant_id}/orchestration")
def orchestration_board(tenant_id: str, uid=Depends(current_user)):
    return _views_call(orchestration.board, uid, tenant_id, _agent_names())


@app.get("/api/tenants/{tenant_id}/orchestration/team")
def orchestration_team(tenant_id: str, uid=Depends(current_user)):
    return _views_call(orchestration.team, uid, tenant_id)


class GoalStep(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    title: str = Field(default="", max_length=200)
    instruction: str = Field(min_length=3, max_length=1800)
    uses: str = Field(min_length=3, max_length=300)
    together: bool = False


class GoalRequest(BaseModel):
    goal: str = Field(default="", max_length=4000)
    cadence: dict | None = None
    hold: bool = False  # plan it, and wait until the person starts it
    steps: list[GoalStep] = Field(default=[], max_length=orchestration.MAX_STEPS)


@app.post("/api/tenants/{tenant_id}/goals", status_code=201)
def create_goal(tenant_id: str, body: GoalRequest, uid=Depends(current_user)):
    return _views_call(lambda: orchestration.create(uid, tenant_id, body.goal, body.cadence, hold=body.hold, steps=[s.model_dump() for s in body.steps]))


@app.get("/api/tenants/{tenant_id}/goals/{goal_id}")
def get_goal(tenant_id: str, goal_id: str, uid=Depends(current_user)):
    return _views_call(orchestration.get, uid, tenant_id, goal_id)


class GoalSteps(BaseModel):
    steps: list[GoalStep] = Field(max_length=orchestration.MAX_STEPS)


@app.put("/api/tenants/{tenant_id}/goals/{goal_id}/steps")
def change_goal_steps(tenant_id: str, goal_id: str, body: GoalSteps, uid=Depends(current_user)):
    return _views_call(orchestration.change_steps, uid, tenant_id, goal_id, [s.model_dump() for s in body.steps])


class GoalMessage(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


@app.post("/api/tenants/{tenant_id}/goals/{goal_id}/messages")
def tell_coordinator(tenant_id: str, goal_id: str, body: GoalMessage, uid=Depends(current_user)):
    return _views_call(orchestration.instruct, uid, tenant_id, goal_id, body.text)


class GoalStepDecision(BaseModel):
    action: Literal["approve", "reject", "answer", "retry", "skip", "done"]
    text: str | None = Field(default=None, max_length=2000)
    always: bool = False


@app.post("/api/tenants/{tenant_id}/goals/{goal_id}/steps/{step_id}")
def decide_goal_step(tenant_id: str, goal_id: str, step_id: str, body: GoalStepDecision, uid=Depends(current_user)):
    return _views_call(orchestration.answer_step, uid, tenant_id, goal_id, step_id, body.action, body.text, body.always)


@app.post("/api/tenants/{tenant_id}/goals/{goal_id}/{action}")
def control_goal(tenant_id: str, goal_id: str, action: Literal["pause", "resume", "cancel", "again", "stop_repeating"], uid=Depends(current_user)):
    return _views_call(orchestration.control, uid, tenant_id, goal_id, action)


@app.get("/api/agent-actions/agents")
def action_agents():
    return agent_actions.catalogue()


@app.get("/api/tenants/{tenant_id}/agent-actions/targets")
def action_targets(tenant_id: str, uid=Depends(current_user)):
    return _views_call(agent_actions.targets, uid, tenant_id, False)


class AgentActionRequest(BaseModel):
    agent: str = Field(default="erp", max_length=40)
    instruction: str = Field(min_length=3, max_length=2000)
    connector_id: str = Field(min_length=1, max_length=64)
    tool: str = Field(min_length=1, max_length=128)
    count: int | None = Field(default=None, ge=1, le=25)
    background: bool = False
    records: list[dict] | None = Field(default=None, max_length=agent_actions.MAX_IMPORT)


@app.post("/api/tenants/{tenant_id}/agent-actions", status_code=201)
def create_agent_action(tenant_id: str, body: AgentActionRequest, uid=Depends(current_user)):
    if body.background and not body.records:
        return _views_call(agent_actions.start, uid, tenant_id, body.model_dump())
    return _views_call(agent_actions.create, uid, tenant_id, body.model_dump())


@app.get("/api/tenants/{tenant_id}/agent-actions")
def list_agent_actions(tenant_id: str, uid=Depends(current_user)):
    return _views_call(agent_actions.list_actions, uid, tenant_id)


@app.get("/api/tenants/{tenant_id}/agent-actions/{action_id}")
def get_agent_action(tenant_id: str, action_id: str, uid=Depends(current_user)):
    return _views_call(agent_actions.get, uid, tenant_id, action_id)


class AgentActionRecords(BaseModel):
    records: list[dict] = Field(min_length=1, max_length=agent_actions.MAX_IMPORT)


class ActionImport(BaseModel):
    connector_id: str = Field(min_length=1, max_length=64)
    tool: str = Field(min_length=1, max_length=128)
    name: str | None = Field(default=None, max_length=200)
    data_base64: str | None = Field(default=None, max_length=21_000_000)
    url: str | None = Field(default=None, max_length=2000)
    mapping: dict[str, str] | None = None


@app.post("/api/tenants/{tenant_id}/agent-action-imports")
def preview_action_import(tenant_id: str, body: ActionImport, uid=Depends(current_user)):
    return _views_call(agent_actions.preview_import, uid, tenant_id, body.model_dump())


@app.post("/api/tenants/{tenant_id}/agent-actions/{action_id}/retry")
def retry_agent_action(tenant_id: str, action_id: str, unsure: bool = False, uid=Depends(current_user)):
    return _views_call(agent_actions.retry, uid, tenant_id, action_id, unsure)


@app.get("/api/tenants/{tenant_id}/standing-approvals")
def list_standing_approvals(tenant_id: str, uid=Depends(current_user)):
    return _views_call(agent_actions.list_standing, uid, tenant_id)


@app.delete("/api/tenants/{tenant_id}/standing-approvals/{standing_id}")
def end_standing_approval(tenant_id: str, standing_id: str, uid=Depends(current_user)):
    return _views_call(agent_actions.end_standing, uid, tenant_id, standing_id)


@app.put("/api/tenants/{tenant_id}/agent-actions/{action_id}/records")
def update_agent_action(tenant_id: str, action_id: str, body: AgentActionRecords, uid=Depends(current_user)):
    return _views_call(agent_actions.update_records, uid, tenant_id, action_id, body.records)


@app.get("/api/tenants/{tenant_id}/agent-tower")
def agent_tower_overview(tenant_id:str,uid=Depends(current_user)):
    return erp_call(agent_tower.overview,uid,tenant_id,agents(),set(agent_capabilities()["supported"]))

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
    """aadhi.io is the company site, aadhi.online is the app, aadhi.shop is the marketplace."""
    if _agent_host(request):
        return web_assets.page(request, ROOT / "apps/workspace/index.html")
    if _is_shop_host(request):
        return FileResponse(ROOT / "apps/workspace/public/marketplace.html")
    if _app_host(request):
        return RedirectResponse("/workspace", status_code=302)
    return FileResponse(ROOT / "apps/workspace/public/home.html")

@app.get("/manifest.webmanifest",include_in_schema=False)
def web_manifest():
    return FileResponse(ROOT / "apps/workspace/public/manifest.webmanifest", media_type="application/manifest+json")

@app.get("/favicon.ico",include_in_schema=False)
def favicon():
    return FileResponse(ROOT / "apps/workspace/public/favicon.ico", media_type="image/x-icon")

@app.get("/pricing",include_in_schema=False)
def pricing_page():
    return RedirectResponse("https://aadhi.io/#pricing", status_code=302)

# ---------------------------------------------------------------- Accounts, billing and environments

def account_call(fn,*args,**kwargs):
    try:
        return fn(*args,**kwargs)
    except PermissionError as exc:
        raise HTTPException(403,str(exc) or "Access denied")
    except LookupError as exc:
        raise HTTPException(404,str(exc))
    except OverflowError as exc:
        raise HTTPException(429,str(exc))
    except ValueError as exc:
        raise HTTPException(422,str(exc))
    except ConnectionError as exc:
        raise HTTPException(502,str(exc))

def _email_of(uid):
    with storage.connection() as db:
        row=db.execute("SELECT email FROM users WHERE id=?",(uid,)).fetchone()
    return row["email"] if row else ""

def _member(uid,tenant):
    with storage.connection() as db:
        try:
            return identity.require_membership(db,uid,tenant)
        except PermissionError:
            raise HTTPException(403,"Tenant access denied")

@app.get("/api/tenants/{tenant_id}/subscription")
def tenant_subscription(tenant_id:str,uid=Depends(current_user)):
    _member(uid,tenant_id)
    return accounts.describe(tenant_id)

@app.get("/api/tenants/{tenant_id}/environment")
def tenant_environment(tenant_id:str,uid=Depends(current_user)):
    _member(uid,tenant_id)
    return accounts.environment(tenant_id)

class EnvironmentChange(BaseModel):
    environment: Literal["sandbox","dev","test","prod"]
    acknowledge: bool = False

@app.put("/api/tenants/{tenant_id}/environment")
def change_environment(tenant_id:str,body:EnvironmentChange,uid=Depends(current_user)):
    return account_call(accounts.set_environment,uid,tenant_id,body.environment,body.acknowledge)

@app.get("/api/tenants/{tenant_id}/billing")
def billing_overview(tenant_id:str,uid=Depends(current_user)):
    return account_call(billing.overview,uid,tenant_id)

class OrderRequest(BaseModel):
    plan: Literal["pro","business","enterprise"]
    cycle: Literal["monthly","yearly"] = "monthly"
    method: Literal["quote","invoice"] = "quote"  # "invoice": pages opened before quotes replaced prices
    name: str | None = Field(default=None,max_length=200)
    gstin: str | None = Field(default=None,max_length=20)
    address: str | None = Field(default=None,max_length=500)
    note: str | None = Field(default=None,max_length=1000)

@app.post("/api/tenants/{tenant_id}/billing/orders",status_code=201)
def billing_order(tenant_id:str,body:OrderRequest,uid=Depends(current_user)):
    return account_call(billing.request_quote,uid,tenant_id,body.plan,body.cycle,body.model_dump(include={"name","gstin","address","note"}))

class UpiReference(BaseModel):
    reference: str = Field(min_length=6,max_length=40)

@app.post("/api/tenants/{tenant_id}/billing/orders/{order_id}/upi-reference")
def billing_upi_reference(tenant_id:str,order_id:str,body:UpiReference,uid=Depends(current_user)):
    return account_call(billing.submit_upi_reference,uid,tenant_id,order_id,body.reference)

@app.get("/api/tenants/{tenant_id}/billing/orders/{order_id}/upi")
def billing_upi(tenant_id:str,order_id:str,uid=Depends(current_user)):
    order=account_call(billing.invoice,uid,tenant_id,order_id)
    if order["method"]!="upi" or not billing.upi_details():
        raise HTTPException(404,"Not a UPI order")
    return billing.upi_payload(order_id,order["total"])

@app.post("/api/tenants/{tenant_id}/billing/orders/{order_id}/cancel",status_code=204)
def billing_cancel(tenant_id:str,order_id:str,uid=Depends(current_user)):
    account_call(billing.cancel_order,uid,tenant_id,order_id)
    return Response(status_code=204)

@app.get("/api/tenants/{tenant_id}/billing/orders/{order_id}/invoice")
def billing_invoice(tenant_id:str,order_id:str,uid=Depends(current_user)):
    return account_call(billing.invoice,uid,tenant_id,order_id)

@app.get("/api/billing/razorpay/return",include_in_schema=False)
def billing_gateway_return(request:Request):
    try:
        result=billing.verify_return(dict(request.query_params))
    except (PermissionError,LookupError):
        return RedirectResponse("/billing?payment=failed",status_code=302)
    return RedirectResponse("/billing?payment="+("paid" if result.get("status")=="paid" else "pending"),status_code=302)

@app.post("/api/billing/razorpay/webhook",include_in_schema=False)
async def billing_gateway_webhook(request:Request):
    body=await request.body()
    try:
        return billing.handle_webhook(body,request.headers.get("x-razorpay-signature"))
    except PermissionError as exc:
        raise HTTPException(401,str(exc))
    except LookupError as exc:
        raise HTTPException(404,str(exc))

@app.get("/api/admin/organizations")
def admin_organizations(uid=Depends(current_user)):
    return account_call(accounts.list_organizations,_email_of(uid))

class SubscriptionChange(BaseModel):
    status: Literal["trial","active","expired","complimentary"] | None = None
    plan: Literal["trial","pro","business","enterprise","complimentary"] | None = None
    extend_days: int | None = Field(default=None,ge=1,le=730)

@app.post("/api/admin/organizations/{tenant_id}/subscription")
def admin_subscription(tenant_id:str,body:SubscriptionChange,uid=Depends(current_user)):
    return account_call(accounts.admin_set_subscription,_email_of(uid),tenant_id,body.status,body.extend_days,body.plan)

@app.get("/api/admin/orders")
def admin_orders(uid=Depends(current_user)):
    return account_call(billing.admin_orders,_email_of(uid))

class ManualPayment(BaseModel):
    reference: str = Field(min_length=1,max_length=80)
    amount: int | None = Field(default=None,ge=100)

@app.post("/api/admin/orders/{order_id}/paid")
def admin_order_paid(order_id:str,body:ManualPayment,uid=Depends(current_user)):
    return account_call(billing.admin_mark_paid,_email_of(uid),order_id,body.reference,body.amount)

@app.get("/api/admin/emails")
def admin_emails(uid=Depends(current_user)):
    if not accounts.is_platform_admin(_email_of(uid)):
        raise HTTPException(403,"Platform administrator required")
    return {"smtp_configured":mailer.configured(),"emails":mailer.recent()}

class ForgotPassword(BaseModel):
    email: str = Field(min_length=3,max_length=254)

@app.post("/api/password/forgot")
def password_forgot(body:ForgotPassword):
    return support.request_reset(body.email)

class ResetToken(BaseModel):
    token: str = Field(min_length=20,max_length=128)

@app.post("/api/password/reset/peek")
def password_reset_peek(body:ResetToken):
    return account_call(support.peek_reset,body.token)

class ResetPassword(ResetToken):
    password: str = Field(min_length=1,max_length=1024)

@app.post("/api/password/reset")
def password_reset(body:ResetPassword):
    return account_call(support.complete_reset,body.token,body.password)

@app.get("/api/admin/users")
def admin_users(q:str="",limit:int=50,uid=Depends(current_user)):
    return account_call(support.find_users,_email_of(uid),q,limit)

@app.post("/api/admin/users/{user_id}/password-reset")
def admin_user_reset(user_id:str,uid=Depends(current_user)):
    return account_call(support.operator_send_reset,_email_of(uid),user_id)

@app.post("/api/admin/users/{user_id}/verify-email")
def admin_user_verify(user_id:str,uid=Depends(current_user)):
    return account_call(support.operator_verify_email,_email_of(uid),user_id)

@app.post("/api/admin/users/{user_id}/sign-out")
def admin_user_sign_out(user_id:str,uid=Depends(current_user)):
    return account_call(support.operator_sign_out,_email_of(uid),user_id)

class SuspendUser(BaseModel):
    suspended: bool
    reason: str = Field(default="",max_length=300)

@app.post("/api/admin/users/{user_id}/suspension")
def admin_user_suspend(user_id:str,body:SuspendUser,uid=Depends(current_user)):
    return account_call(support.operator_suspend,_email_of(uid),user_id,body.suspended,body.reason)

@app.get("/api/admin/organizations/{tenant_id}")
def admin_organization(tenant_id:str,uid=Depends(current_user)):
    return account_call(support.organization_detail,_email_of(uid),tenant_id)

@app.post("/api/admin/lifecycle/run")
def admin_lifecycle(uid=Depends(current_user)):
    if not accounts.is_platform_admin(_email_of(uid)):
        raise HTTPException(403,"Platform administrator required")
    return accounts.sweep()

@app.get("/shop",include_in_schema=False)
def public_shop():
    return FileResponse(ROOT / "apps/workspace/public/marketplace.html")

@app.get("/privacy",include_in_schema=False)
@app.get("/terms",include_in_schema=False)
@app.get("/data-policy",include_in_schema=False)
@app.get("/refunds",include_in_schema=False)
@app.get("/acceptable-use",include_in_schema=False)
@app.get("/legal",include_in_schema=False)
def legal_page():
    return FileResponse(ROOT / "apps/workspace/public/legal.html")

# ---------------------------------------------------------------- Integration Hub

def connector_call(fn,*args,**kwargs):
    try:
        return fn(*args,**kwargs)
    except PermissionError as exc:
        raise HTTPException(403,str(exc) or "Access denied")
    except LookupError as exc:
        raise HTTPException(404,str(exc).strip("'") or "Not found")
    except OverflowError as exc:
        raise HTTPException(429 if "rate" in str(exc).lower() else 409,str(exc))
    except connectors.ConnectorError as exc:
        raise HTTPException(502,str(exc))
    except ValueError as exc:
        raise HTTPException(422,str(exc))

class ConnectorCreate(BaseModel):
    template: str = Field(min_length=1,max_length=80)
    name: str | None = Field(default=None,max_length=80)
    base_url: str | None = Field(default=None,max_length=2048)
    auth_type: Literal["none","bearer","api_key","basic"] | None = None
    auth_header: str | None = Field(default=None,max_length=64)
    secret: str | None = Field(default=None,max_length=8192)
    rate_limit: int | None = Field(default=None,ge=1,le=600)

class ConnectorUpdate(BaseModel):
    name: str | None = Field(default=None,max_length=80)
    base_url: str | None = Field(default=None,max_length=2048)
    auth_type: Literal["none","bearer","api_key","basic"] | None = None
    auth_header: str | None = Field(default=None,max_length=64)
    secret: str | None = Field(default=None,max_length=8192)
    status: Literal["active","disabled"] | None = None
    rate_limit: int | None = Field(default=None,ge=1,le=600)

class ToolPolicy(BaseModel):
    enabled: bool

class ToolCall(BaseModel):
    arguments: dict[str,Any] = Field(default_factory=dict)

class McpTokenCreate(BaseModel):
    name: str = Field(min_length=1,max_length=80)
    scope: Literal["read","write"] = "read"
    days: int = Field(default=90,ge=1,le=365)

@app.get("/api/connectors/directory")
def connector_directory():
    return connectors.directory()

@app.get("/api/tenants/{tenant_id}/connectors")
def list_connectors(tenant_id:str,uid=Depends(current_user)):
    return connector_call(connectors.list_connectors,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/connectors",status_code=201)
def create_connector(tenant_id:str,body:ConnectorCreate,uid=Depends(current_user)):
    return connector_call(connectors.create,uid,tenant_id,body.model_dump())

@app.get("/api/tenants/{tenant_id}/connectors/{connector_id}")
def get_connector(tenant_id:str,connector_id:str,uid=Depends(current_user)):
    return connector_call(connectors.get,uid,tenant_id,connector_id)

@app.patch("/api/tenants/{tenant_id}/connectors/{connector_id}")
def update_connector(tenant_id:str,connector_id:str,body:ConnectorUpdate,uid=Depends(current_user)):
    return connector_call(connectors.update,uid,tenant_id,connector_id,body.model_dump())

@app.delete("/api/tenants/{tenant_id}/connectors/{connector_id}",status_code=204)
def delete_connector(tenant_id:str,connector_id:str,uid=Depends(current_user)):
    connector_call(connectors.delete,uid,tenant_id,connector_id)
    return Response(status_code=204)

@app.post("/api/tenants/{tenant_id}/connectors/{connector_id}/test")
def test_connector(tenant_id:str,connector_id:str,uid=Depends(current_user)):
    return connector_call(connectors.test,uid,tenant_id,connector_id)

@app.put("/api/tenants/{tenant_id}/connectors/{connector_id}/tools/{tool}")
def set_connector_tool(tenant_id:str,connector_id:str,tool:str,body:ToolPolicy,uid=Depends(current_user)):
    return connector_call(connectors.set_tool_policy,uid,tenant_id,connector_id,tool,body.enabled)

@app.post("/api/tenants/{tenant_id}/connectors/{connector_id}/tools/{tool}/call")
def call_connector_tool(tenant_id:str,connector_id:str,tool:str,body:ToolCall,uid=Depends(current_user)):
    return connector_call(connectors.call_tool,uid,tenant_id,connector_id,tool,body.arguments)

@app.get("/api/tenants/{tenant_id}/connector-tools")
def connector_tools(tenant_id:str,uid=Depends(current_user)):
    return connector_call(connectors.available_tools,uid,tenant_id)

@app.get("/api/tenants/{tenant_id}/connector-audit")
def connector_audit(tenant_id:str,uid=Depends(current_user)):
    return connector_call(connectors.audit_log,uid,tenant_id)

@app.get("/api/tenants/{tenant_id}/mcp-tokens")
def list_mcp_tokens(tenant_id:str,uid=Depends(current_user)):
    return connector_call(mcp_server.list_tokens,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/mcp-tokens",status_code=201)
def create_mcp_token(tenant_id:str,body:McpTokenCreate,uid=Depends(current_user)):
    return connector_call(mcp_server.create_token,uid,tenant_id,body.name,body.scope,body.days)

@app.delete("/api/tenants/{tenant_id}/mcp-tokens/{token_id}",status_code=204)
def revoke_mcp_token(tenant_id:str,token_id:str,uid=Depends(current_user)):
    connector_call(mcp_server.revoke_token,uid,tenant_id,token_id)
    return Response(status_code=204)

def public_base_url(request: Request):
    return os.environ.get("AADHI_PUBLIC_URL") or str(request.base_url)

@app.get("/api/mcp-server")
def mcp_server_info(request: Request):
    return mcp_server.server_info(public_base_url(request))

def mcp_origin_allowed(request: Request):
    origin=request.headers.get("origin")
    if not origin:
        return True
    allowed={o.strip().rstrip("/") for o in os.environ.get("AADHI_MCP_ALLOWED_ORIGINS","").split(",") if o.strip()}
    allowed.add(public_base_url(request).rstrip("/"))
    return origin.rstrip("/") in allowed

def mcp_unauthorized():
    return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32001,"message":"Authentication required: send an AADHI MCP access token as a Bearer token"}},
                        status_code=401,headers={"WWW-Authenticate":'Bearer realm="aadhi-mcp"'})

@app.post("/mcp",include_in_schema=False)
@app.post("/mcp/",include_in_schema=False)
async def mcp_endpoint(request: Request):
    if not mcp_origin_allowed(request):
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Origin not allowed"}},status_code=403)
    header=request.headers.get("authorization","")
    ctx=mcp_server.authenticate(header[7:].strip()) if header[:7].lower()=="bearer " else None
    if not ctx:
        return mcp_unauthorized()
    if not accounts.writable(ctx["tenant"]):
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32002,"message":accounts.PAUSED_MESSAGE}},status_code=402)
    if not mcp_server.allow_request(ctx["token_id"]):
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32000,"message":"Rate limit exceeded"}},status_code=429,headers={"Retry-After":"60"})
    raw=await request.body()
    if len(raw)>256_000:
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Request too large"}},status_code=413)
    try:
        message=json.loads(raw)
    except ValueError:
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Parse error"}},status_code=400)
    from starlette.concurrency import run_in_threadpool
    if isinstance(message,list):
        if not message or len(message)>20:
            return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid batch"}},status_code=400)
        responses=[r for r in [await run_in_threadpool(mcp_server.handle,m,ctx) for m in message] if r is not None]
        return JSONResponse(responses) if responses else Response(status_code=202)
    response=await run_in_threadpool(mcp_server.handle,message,ctx)
    if response is None:
        return Response(status_code=202)
    return JSONResponse(response)

@app.get("/mcp",include_in_schema=False)
@app.get("/mcp/",include_in_schema=False)
@app.delete("/mcp",include_in_schema=False)
@app.delete("/mcp/",include_in_schema=False)
def mcp_stream_not_supported():
    return Response(status_code=405,headers={"Allow":"POST"})

# ------------------------------------------- Aadhi Universe, OpenAI-compatible API

def _compat_error(status,message,code="invalid_request_error",headers=None):
    return JSONResponse(ai_compat.error_body(message,code),status_code=status,headers=headers)

def _compat_auth(request: Request):
    """Aadhi access tokens (the MCP tokens) authenticate outside tools; a helper that Aadhi runs has a key for this API alone. Returns (ctx, error_response)."""
    header=request.headers.get("authorization","")
    key=header[7:].strip() if header[:7].lower()=="bearer " else ""
    ctx=mcp_server.authenticate(key) or helpers.authenticate(key)
    if not ctx:
        return None,_compat_error(401,"Send an Aadhi access token as the API key (Settings > Integrations > Access tokens)","invalid_api_key",
                                  {"WWW-Authenticate":'Bearer realm="aadhi-universe"'})
    if not accounts.writable(ctx["tenant"]):
        return None,_compat_error(402,accounts.PAUSED_MESSAGE,"subscription_expired")
    if not mcp_server.allow_request(ctx["token_id"]):
        return None,_compat_error(429,"Too many requests for this token. Try again in a minute.","rate_limit_exceeded",{"Retry-After":"60"})
    return ctx,None

def _compat_failure(exc):
    error=_assistant_error(exc)
    return error.status_code,error.detail

@app.get("/api/openai/v1/models")
def compat_models(request: Request):
    ctx,denied=_compat_auth(request)
    if denied:
        return denied
    return ai_compat.list_models(ctx["tenant"])

@app.post("/api/openai/v1/chat/completions")
async def compat_chat(request: Request):
    ctx,denied=_compat_auth(request)
    if denied:
        return denied
    try:
        body=await request.json()
    except ValueError:
        return _compat_error(400,"Request body must be valid JSON")
    try:
        prepared=await run_in_threadpool(ai_compat.prepare,ctx,body)
    except ai_compat.CompatError as exc:
        return _compat_error(exc.status,str(exc),exc.code)
    except Exception as exc:
        status,message=_compat_failure(exc)
        return _compat_error(status,message,"server_error" if status>=500 else "invalid_request_error")
    if prepared["tools"] is not None:
        if body.get("stream") is True:
            return StreamingResponse(ai_compat.with_keepalive(ai_compat.tool_sse(prepared,_compat_failure)),media_type="text/event-stream",
                                     headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})
        try:
            return await run_in_threadpool(ai_compat.tool_completion,prepared)
        except Exception as exc:
            status,message=_compat_failure(exc)
            return _compat_error(status,message,"server_error" if status>=500 else "invalid_request_error")
    if body.get("stream") is True:
        return StreamingResponse(ai_compat.with_keepalive(ai_compat.sse(prepared,_compat_failure)),media_type="text/event-stream",
                                 headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})
    try:
        return await run_in_threadpool(ai_compat.complete,prepared)
    except Exception as exc:
        status,message=_compat_failure(exc)
        return _compat_error(status,message,"server_error" if status>=500 else "invalid_request_error")

# ---------------------------------------------------------------- Agent Builder

class AgentSample(BaseModel):
    id: str = Field(max_length=60)
    options: dict[str,str] = Field(default_factory=dict, max_length=5)

class AgentDesign(BaseModel):
    purpose: str = Field(min_length=10, max_length=2000)
    sample: AgentSample | None = None

class AgentCreate(BaseModel):
    purpose: str = Field(min_length=10, max_length=2000)
    name: str | None = Field(default=None, max_length=80)
    schedule: dict[str,Any] | None = None
    settings: dict[str,Any] | None = None

class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    status: Literal["active","paused"] | None = None
    schedule: dict[str,Any] | None = None
    settings: dict[str,Any] | None = None

class AgentDecision(BaseModel):
    approve: list[str] = Field(default_factory=list, max_length=200)
    override: list[str] = Field(default_factory=list, max_length=200)
    reject: bool = False

@app.get("/api/agent-builder/examples")
def agent_builder_examples():
    return agent_builder.EXAMPLES

@app.post("/api/agent-builder/design")
def agent_builder_design(body:AgentDesign,uid=Depends(current_user)):
    return connector_call(agent_builder.design,body.purpose,body.sample.model_dump() if body.sample else None)

@app.get("/api/agent-samples")
def agent_sample_list():
    from . import agent_samples
    return agent_samples.catalogue()

@app.post("/api/tenants/{tenant_id}/agent-samples/try")
def try_agent_sample(tenant_id:str,body:AgentSample,uid=Depends(current_user)):
    from . import agent_samples
    return connector_call(agent_samples.try_out,uid,tenant_id,body.model_dump())

@app.get("/api/tenants/{tenant_id}/custom-agents")
def custom_agents(tenant_id:str,uid=Depends(current_user)):
    return connector_call(agent_builder.list_agents,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/custom-agents",status_code=201)
def create_custom_agent(tenant_id:str,body:AgentCreate,uid=Depends(current_user)):
    fields=body.model_dump(exclude_unset=True)
    return connector_call(agent_builder.create,uid,tenant_id,fields.pop("purpose"),**fields,background=True)

@app.get("/api/tenants/{tenant_id}/custom-agents/tower")
def custom_agent_tower(tenant_id:str,uid=Depends(current_user)):
    return connector_call(agent_builder.tower,uid,tenant_id)

@app.get("/api/tenants/{tenant_id}/custom-agents/runs")
def custom_agent_runs(tenant_id:str,agent:str|None=None,uid=Depends(current_user)):
    return connector_call(agent_builder.list_runs,uid,tenant_id,agent)

@app.get("/api/tenants/{tenant_id}/custom-agents/runs/{run_id}")
def custom_agent_run(tenant_id:str,run_id:str,uid=Depends(current_user)):
    return connector_call(agent_builder.get_run,uid,tenant_id,run_id)

@app.post("/api/tenants/{tenant_id}/custom-agents/runs/{run_id}/decision")
def custom_agent_decision(tenant_id:str,run_id:str,body:AgentDecision,uid=Depends(current_user)):
    return connector_call(agent_builder.decide,uid,tenant_id,run_id,body.approve,body.reject,override_ids=body.override)

@app.get("/api/tenants/{tenant_id}/custom-agents/{agent_id}")
def custom_agent(tenant_id:str,agent_id:str,uid=Depends(current_user)):
    return connector_call(agent_builder.get_agent,uid,tenant_id,agent_id)

@app.patch("/api/tenants/{tenant_id}/custom-agents/{agent_id}")
def update_custom_agent(tenant_id:str,agent_id:str,body:AgentUpdate,uid=Depends(current_user)):
    return connector_call(agent_builder.update,uid,tenant_id,agent_id,body.model_dump(exclude_unset=True))

@app.delete("/api/tenants/{tenant_id}/custom-agents/{agent_id}",status_code=204)
def retire_custom_agent(tenant_id:str,agent_id:str,uid=Depends(current_user)):
    connector_call(agent_builder.retire,uid,tenant_id,agent_id)
    return Response(status_code=204)

@app.post("/api/tenants/{tenant_id}/custom-agents/{agent_id}/runs",status_code=201)
def run_custom_agent(tenant_id:str,agent_id:str,uid=Depends(current_user)):
    return connector_call(agent_builder.start_run,uid,tenant_id,agent_id,"manual","workspace",background=True)

class VideoCreate(BaseModel):
    concept: str = Field(min_length=3,max_length=3000)
    shape: Literal["wide","tall","square"] = "wide"
    seconds: Literal[15,30,60] = 30

class VideoUpdate(BaseModel):
    board: dict[str,Any] | None = None
    shape: Literal["wide","tall","square"] | None = None

class VideoRewrite(BaseModel):
    change: str | None = Field(default=None,max_length=1000)
    idea: int | None = Field(default=None,ge=0,le=2)
    simple: bool = False

@app.get("/api/tenants/{tenant_id}/videos")
def video_list(tenant_id:str,uid=Depends(current_user)):
    return connector_call(videos.list_videos,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/videos",status_code=202)
def video_create(tenant_id:str,body:VideoCreate,uid=Depends(current_user)):
    return connector_call(videos.create,uid,tenant_id,body.concept,body.shape,body.seconds)

@app.get("/api/tenants/{tenant_id}/videos/{video_id}")
def video_get(tenant_id:str,video_id:str,uid=Depends(current_user)):
    return connector_call(videos.get,uid,tenant_id,video_id)

@app.patch("/api/tenants/{tenant_id}/videos/{video_id}")
def video_update(tenant_id:str,video_id:str,body:VideoUpdate,uid=Depends(current_user)):
    return connector_call(videos.update,uid,tenant_id,video_id,body.board,body.shape)

@app.post("/api/tenants/{tenant_id}/videos/{video_id}/rewrite",status_code=202)
def video_rewrite(tenant_id:str,video_id:str,body:VideoRewrite,uid=Depends(current_user)):
    if body.simple:
        return connector_call(videos.plainly,uid,tenant_id,video_id)
    return connector_call(videos.rewrite,uid,tenant_id,video_id,body.change,True,body.idea)

@app.delete("/api/tenants/{tenant_id}/videos/{video_id}",status_code=204)
def video_delete(tenant_id:str,video_id:str,uid=Depends(current_user)):
    connector_call(videos.delete,uid,tenant_id,video_id)
    return Response(status_code=204)

class SocialSource(BaseModel):
    connector_id: str = Field(max_length=80)
    tool: str = Field(max_length=128)

class SocialRequest(BaseModel):
    brief: str = Field(min_length=3,max_length=3000)
    networks: list[Literal["facebook","instagram","youtube"]] = Field(min_length=1,max_length=3)
    use: list[SocialSource] = Field(default=[],max_length=5)
    tz_offset_minutes: int = Field(default=330,ge=-720,le=840)

class SocialEdit(BaseModel):
    title: str | None = Field(default=None,max_length=200)
    text: str | None = Field(default=None,max_length=10000)
    privacy: Literal["public","unlisted","private"] | None = None
    kids: bool | None = None
    shape: Literal["wide","tall"] | None = None
    publish_at: int | None = None
    account_id: str | None = Field(default=None,max_length=80)
    picture: dict[str,Any] | None = None
    media: Literal["drawn","own","none"] | None = None
    media_id: str | None = Field(default=None,max_length=80)

class SocialDecision(BaseModel):
    action: Literal["approve","take_back","discard","was_posted","not_posted"]
    version: int | None = None

class SocialCode(BaseModel):
    state: str = Field(min_length=20,max_length=200)
    code: str = Field(min_length=5,max_length=4000)

class SocialLogin(BaseModel):
    provider: Literal["meta","google"] = "meta"

class SocialPages(BaseModel):
    state: str = Field(min_length=20,max_length=200)
    pages: list[str] = Field(min_length=1,max_length=50)

@app.get("/api/tenants/{tenant_id}/social")
def social_overview(tenant_id:str,uid=Depends(current_user)):
    return connector_call(social.overview,uid,tenant_id)

@app.get("/api/tenants/{tenant_id}/social/sources")
def social_sources(tenant_id:str,uid=Depends(current_user)):
    return connector_call(social.sources,uid,tenant_id)

@app.post("/api/tenants/{tenant_id}/social/login")
def social_login(tenant_id:str,body:SocialLogin,uid=Depends(current_user)):
    return connector_call(social.start_login,uid,tenant_id,body.provider)

@app.post("/api/tenants/{tenant_id}/social/login/finish")
def social_login_finish(tenant_id:str,body:SocialCode,uid=Depends(current_user)):
    return connector_call(social.finish_login,uid,tenant_id,body.state,body.code)

@app.post("/api/tenants/{tenant_id}/social/login/choose")
def social_login_choose(tenant_id:str,body:SocialPages,uid=Depends(current_user)):
    return connector_call(social.choose_accounts,uid,tenant_id,body.state,body.pages)

@app.delete("/api/tenants/{tenant_id}/social/accounts/{account_id}")
def social_disconnect(tenant_id:str,account_id:str,uid=Depends(current_user)):
    return connector_call(social.disconnect,uid,tenant_id,account_id)

@app.post("/api/tenants/{tenant_id}/social/requests",status_code=202)
def social_create(tenant_id:str,body:SocialRequest,uid=Depends(current_user)):
    return connector_call(social.create,uid,tenant_id,body.brief,body.networks,[u.model_dump() for u in body.use],body.tz_offset_minutes)

@app.get("/api/tenants/{tenant_id}/social/requests/{request_id}")
def social_request(tenant_id:str,request_id:str,uid=Depends(current_user)):
    return connector_call(social.get,uid,tenant_id,request_id)

@app.post("/api/tenants/{tenant_id}/social/requests/{request_id}/rewrite",status_code=202)
def social_rewrite(tenant_id:str,request_id:str,body:VideoRewrite,uid=Depends(current_user)):
    return connector_call(social.rewrite,uid,tenant_id,request_id,body.change)

@app.delete("/api/tenants/{tenant_id}/social/requests/{request_id}",status_code=204)
def social_delete(tenant_id:str,request_id:str,uid=Depends(current_user)):
    connector_call(social.delete,uid,tenant_id,request_id)
    return Response(status_code=204)

@app.patch("/api/tenants/{tenant_id}/social/posts/{post_id}")
def social_edit(tenant_id:str,post_id:str,body:SocialEdit,uid=Depends(current_user)):
    return connector_call(social.edit,uid,tenant_id,post_id,body.model_dump(exclude_unset=True))

@app.post("/api/tenants/{tenant_id}/social/posts/{post_id}/decision")
def social_decide(tenant_id:str,post_id:str,body:SocialDecision,uid=Depends(current_user)):
    return connector_call(social.decide,uid,tenant_id,post_id,body.action,body.version)

@app.post("/api/tenants/{tenant_id}/social/media",status_code=201)
async def social_media_add(tenant_id:str,request:Request,uid=Depends(current_user)):
    data=bytearray()
    async for part in request.stream():
        data+=part
        if len(data)>social.MAX_VIDEO:
            raise HTTPException(422,"A picture can have up to 8 MB, and a video up to 40 MB")
    return await run_in_threadpool(connector_call,social.add_media,uid,tenant_id,bytes(data))

@app.get("/api/tenants/{tenant_id}/social/media/{media_id}")
def social_media_get(tenant_id:str,media_id:str,uid=Depends(current_user)):
    data,kind=connector_call(social.media,uid,tenant_id,media_id)
    return Response(data,media_type=kind)

@app.api_route("/social-media/{name}",methods=["GET","HEAD"],include_in_schema=False)
def social_media_public(name:str):
    """Facebook and Instagram fetch the picture of a post from here while it is going out."""
    data,kind=connector_call(social.public_media,name.rpartition(".")[0])
    return Response(data,media_type=kind,headers={"Cache-Control":"no-store","X-Robots-Tag":"noindex"})

@app.get("/social",include_in_schema=False)
@app.get("/videos",include_in_schema=False)
@app.get("/actions",include_in_schema=False)
@app.get("/dashboard",include_in_schema=False)
@app.get("/overview",include_in_schema=False)
@app.get("/marketplace",include_in_schema=False)
@app.get("/agent-tower",include_in_schema=False)
@app.get("/builder",include_in_schema=False)
@app.get("/agent-builder",include_in_schema=False)
@app.get("/my-agents",include_in_schema=False)
@app.get("/guide",include_in_schema=False)
@app.get("/demo-agents",include_in_schema=False)
@app.get("/orchestration",include_in_schema=False)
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
@app.get("/integrations",include_in_schema=False)
@app.get("/connectors",include_in_schema=False)
@app.get("/billing",include_in_schema=False)
@app.get("/admin",include_in_schema=False)
@app.get("/security",include_in_schema=False)
def workspace_page(request: Request):
    return web_assets.page(request, ROOT / "apps/workspace/index.html")

@app.get("/login",include_in_schema=False)
@app.get("/signin",include_in_schema=False)
@app.get("/sign-in",include_in_schema=False)
@app.get("/log-in",include_in_schema=False)
def sign_in_address():
    return RedirectResponse("/workspace", status_code=302)

@app.get("/signup",include_in_schema=False)
@app.get("/sign-up",include_in_schema=False)
@app.get("/register",include_in_schema=False)
@app.get("/join",include_in_schema=False)
def sign_up_address():
    return RedirectResponse("/workspace?signup=1", status_code=302)

@app.get("/agents/{agent_id:int}",include_in_schema=False)
def agent_detail_page(agent_id:int, request: Request):
    if not any(agent["id"] == agent_id for agent in agents()):
        raise HTTPException(404,"Agent role not found")
    return workspace_page(request)

app.mount("/",web_assets.Assets(directory=ROOT / "apps/workspace",html=True),name="workspace")
