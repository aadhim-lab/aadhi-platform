# AADHI architecture

AADHI has two products. AI Browser provides a native browsing surface and a separate remote browser workspace. Agent Cloud provides identity, planning, approval, durable execution, the AI gateway, and Application Factory. Cloud workers execute supported work independently of the browser session.

## Implemented private deployment

```mermaid
flowchart LR
    UI["Web workspace"] --> API["FastAPI workspace API"]
    API --> DB[("Tenant database")]
    Worker["Worker and scheduler"] <--> DB
    API --> AI["Model gateway"]
    Worker --> AI
    AI --> Ollama["Private Ollama"]
```

| Layer | Current implementation | Production boundary |
|---|---|---|
| Presentation | React workspace navigation and Agent Studio with existing workspace controllers. Application Factory uses tenant data for bundle activity and static validation. Native browser packages and CI are independent of the web UI. | Use the original AADHI assets, accessible light/dark themes, and visual regression evidence at 360, 768, 1024 and 1440 px. Live build, environment, and deployment panels need measured backend data. |
| Identity and tenant authorization | FastAPI validates bearer sessions, memberships, roles and invitations on the server. Team changes have audit records. | Tenant filters apply to drafts, plans, executions, artifacts and browser sessions. Validate enterprise SSO, MFA and abuse controls before a public enterprise rollout. |
| Planning and execution | The model gateway proposes a plan. The API validates supported task inputs, an owner or admin approves, then the worker claims queue entries and persists per-step results. Schedules and events can enqueue approved plans. | Catalogue visibility does not grant execution. Handlers are explicitly registered. Current executors are advisory or bounded deterministic operations. Validate workload isolation, retry behavior and recovery in the five-host topology before production. |
| Models | Workspace API and worker use operator-configured aliases and routes. Staging reaches VPS2 Ollama over a loopback forward. | Keep provider credentials server-side and assign model routes, budgets and data policies per approved environment. Test private connectivity, concurrent capacity and fallback. |
| Data | SQLite backs the private staging volume. PostgreSQL adapter, offline migration and logical restore are exercised by the VPS5 integration workflow. | Provision a production database and backup identity separate from CI. Validate restore and recovery objectives with the production topology. |
| Application Factory | Source generation stores immutable tenant bundles and digests. Revisions save their source lineage and automatic static structure results with the artifact digest. Operators can also run the shared structure checks in the isolated validator. | Build execution, deployment and rollback require a dedicated runtime, artifact retention and release evidence. |
| Browser execution | Account-bound web browser sessions and isolated Chromium fixtures exist. Native projects use WebView2 on Windows, Electron on Linux/macOS, Android WebView and iPhone WKWebView. | Public remote browsing needs dedicated isolation and egress acceptance. Native public release needs installation, device tests, signing, and secure updates. |

## Core agent lifecycle

```mermaid
sequenceDiagram
    participant User as Workspace user
    participant API as Workspace API
    participant DB as Tenant database
    participant Worker as Agent worker
    User->>API: Submit draft
    API->>DB: Save plan for review
    User->>API: Approve and queue plan
    API->>DB: Store approved run
    loop Registered steps
        Worker->>DB: Claim run and read checkpoints
        Worker->>DB: Save step outcome
    end
    User->>API: Open execution results
    API->>DB: Read tenant-scoped run
```

- Plan proposals do not invoke tools. Model output is untrusted and must pass shape and input checks. Only an authorized owner or admin can approve and queue a plan.
- The worker resolves approved, explicit same-run dependencies. Column projection (55) can feed descriptive statistics (56) or baseline forecast (57). Forecast consumes a projected numeric column and 1–30 periods. The planner and plan revision validate the connection before review, and the worker resolves it from persisted results.
- The queue persists step checkpoints and lease tokens. Retries keep earlier checkpoints and lease-guard writes. Cancellation and tenant stop prevent the affected run from advancing. Current handlers are designed to be side-effect-free.
- Application Factory stores generated source in tenant-scoped artifacts. Source remains inert in the inspector. A recorded static result represents the checked digest and scope, while application runtime acceptance requires later build and deployment tests.

## Five-VPS target deployment

| Host | Role | Required traffic and acceptance |
|---|---|---|
| VPS1 | Gateway, TLS, public web and workspace API | Public HTTPS for the three approved domains. Private access to model and database. Verify routing, same-origin API and sign-in, plus backup gateway configuration. |
| VPS2 | Ollama and private inference | Approved private consumers from VPS1 and VPS3. Inventory and cold/warm inference are verified in staging; measure shared capacity before enabling production traffic. |
| VPS3 | Scheduler, worker and Application Factory orchestration | Private database and model access. Run the same approved artifact as the API. Confirm work continues after browser sign-out, survives worker restart and respects cancellation. |
| VPS4 | Isolated remote browser and build runtime | Private, separately scoped service access. Enforce sandbox, resource limits, constrained egress and cleanup. Verify tenant separation before enabling live work. |
| VPS5 | PostgreSQL, backup and operations | Private PostgreSQL access from approved application roles. Prevent the CI runner and its containers from accessing production credentials or storage. Verify restore on an isolated target. |

VPS1 staging currently keeps workspace and worker together. The split production manifest provides separate VPS1 API and VPS3 worker profiles using a shared PostgreSQL URI and matching immutable image. Acceptance still requires matching model routing and worker coordination across the hosts. Keep the previous staging architecture available until the distributed target is accepted. See the [five-host runbook](vps1-5-production-setup.md) and [release acceptance criteria](release-acceptance.md).
