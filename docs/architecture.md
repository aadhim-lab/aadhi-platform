# AADHI architecture

## Private preview

The workspace is a static web UI served by FastAPI. Tenant membership is checked
in the API for each protected operation. A worker can claim queued work after
the initiating user signs out. The worker and API share a database because job
state, approval, schedules and results outlive HTTP requests.

```mermaid
flowchart LR
    UI["Workspace UI"] --> API["FastAPI"]
    API --> DB["Tenant database"]
    API --> AI["Model gateway"]
    DB <--> Worker["Scheduler and worker"]
    Worker --> AI
```

| Component | Implementation and boundary |
|---|---|
| Identity | `identity.py` handles accounts, bearer sessions, tenant memberships, invitation codes and team audit events. Role checks apply on the server. |
| Planning and execution | `orchestrator.py` proposes steps. `plans.py` handles approval. `runtime.py` claims queue entries and invokes registered capabilities. `scheduling.py` handles intervals and event IDs. |
| Models | `ai_gateway.py` resolves operator-configured model aliases and routes. The workspace and worker use matching settings. Model credentials stay on the server. |
| Storage | The preview uses SQLite. An opt-in PostgreSQL adapter and offline migration are tested on VPS 5. Production topology and recovery objectives require staging validation. |
| Application Factory | The API stores source bundles and integrity digests. Operator-run static validation uses an isolated sandbox. Application builds, deployment and rollback remain open. |
| Browser | The web workspace exposes account-bound offline reservations. Separate Chromium fixtures test isolated browser behavior. Live navigation and native packaging remain open. |
| Control Tower | Tenant summaries expose usage, execution state and operational controls. The Global Control Tower and broader metrics remain open. |

### Approved execution flow

A member submits a draft and requests a plan. An owner or admin reviews the
plan, then queues an approved plan or creates a schedule. The worker executes
supported steps, records output and makes results available in Execution
Monitoring. An unsupported capability remains unavailable. Catalogue entries
describe product scope and runtime coverage is tracked separately.

## Five-VPS target deployment

| Host | Target role | Evidence and open validation |
|---|---|---|
| VPS 1 | Gateway, TLS and web delivery | Private gateway deployment and load tests pending |
| VPS 2 | Ollama and private inference | Local cold and warm inference verified. Gateway connectivity and concurrent load pending |
| VPS 3 | Orchestration and Application Factory | Distributed execution and build lifecycle pending |
| VPS 4 | Runtime and browser isolation | Controlled Chromium fixtures verified. Dedicated-host isolation pending |
| VPS 5 | Data and platform operations, currently development CI | PostgreSQL migration and logical recovery verified in CI. Production data separation and cross-host recovery pending |

Model and database access use private connectivity in the target deployment.
The preview Compose topology stays local and uses one image for the API and
worker. See [deployment](deployment.md) for validation steps and
[requirements traceability](requirements-traceability.md) for open scope.
