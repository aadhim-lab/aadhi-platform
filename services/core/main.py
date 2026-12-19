from typing import Literal
from contextlib import asynccontextmanager
from pathlib import Path
import json
import sqlite3
from fastapi import FastAPI, Depends, HTTPException, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from . import identity, jobs, storage, plans, runtime, scheduling, artifacts, browser_sessions, assistant, ai_gateway, ai_sources, ai_search, control_tower
from .ai_providers import ProviderError

ROOT = Path(__file__).resolve().parents[2]

@asynccontextmanager
async def lifespan(app):
    storage.initialize()
    plans.initialize()
    runtime.initialize()
    scheduling.initialize()
    artifacts.initialize()
    browser_sessions.initialize()
    yield

app = FastAPI(title="AADHI Foundation", version="0.2.0", lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)

@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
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
