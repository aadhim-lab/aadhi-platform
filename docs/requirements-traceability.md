# AADHI requirement traceability

The handoff and browser supplement define the scope. This table tracks sections as workstreams. Individual acceptance criteria remain in the linked sections.

The baseline evidence is [commit 236ad72](https://github.com/aadhim-lab/aadhi-platform/commit/236ad72f5939805e613abfaa81c1b950563d0ec4), the [hosted run](https://github.com/aadhim-lab/aadhi-platform/actions/runs/46367979323) and the [VPS 5 run](https://github.com/aadhim-lab/aadhi-platform/actions/runs/46367979303). Partial status applies to the whole section even where a component has passed. Production acceptance is pending. See [architecture](architecture.md) and [staging gates](deployment.md).

The [team access baseline](https://github.com/aadhim-lab/aadhi-platform/commit/154e56368d891eecd684d252043f4cfa3ffd962b) verified sign-up, sign-in, invitations, role changes and team audit history in the private preview. See [Chromium CI](https://github.com/aadhim-lab/aadhi-platform/actions/runs/46386760237) and [VPS 5 CI](https://github.com/aadhim-lab/aadhi-platform/actions/runs/46386760280).

| ID | Requirement | Status | Source | Verification / dependencies and blockers | Deployment |
|---|---|---|---|---|---|
| 1 | [Development instruction](product-requirements.md#1-development-instruction) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 2 | [AADHI product vision](product-requirements.md#2-aadhi-product-vision) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 3 | [Fundamental operating model](product-requirements.md#3-fundamental-operating-model) | Partial | services/core/orchestrator.py, services/core/worker.py | Planning and execution regression coverage; independent multi-agent workflows pending | Pending |
| 4 | [End-to-end customer journey](product-requirements.md#4-end-to-end-customer-journey) | Partial | apps/workspace, services/core | Account and team onboarding and approved-task flows verified. Trial entitlements, subscriptions and deployment remain open. | Pending |
| 5 | [Complete autonomous agent requirements](product-requirements.md#5-complete-autonomous-agent-requirements) | Partial | services/core/runtime.py, services/core/scheduling.py | Approved-run execution, interval scheduling with pause and resume, and browser-visible step results verified; custom agents and broader triggers pending | Pending |
| 6 | [Mandatory catalogue — all 159 agent roles](product-requirements.md#6-mandatory-catalogue--all-159-agent-roles) | Partial | agents/catalogue.json, services/core/runtime.py | 159 entries in VPS smoke test; role-specific execution coverage incomplete | Pending |
| 7 | [AADHI Agent Studio](product-requirements.md#7-aadhi-agent-studio) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 8 | [AADHI Application Factory](product-requirements.md#8-aadhi-application-factory) | Partial | services/core/application_factory.py, services/core/artifacts.py | Stored artifact validation passed; full application deployment and rollback pending | Pending |
| 9 | [Existing ERP and enterprise application integration](product-requirements.md#9-existing-erp-and-enterprise-application-integration) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 10 | [Universal Integration Hub](product-requirements.md#10-universal-integration-hub) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 11 | [Enterprise private connectivity](product-requirements.md#11-enterprise-private-connectivity) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 12 | [Universal AI Services](product-requirements.md#12-universal-ai-services) | Partial | services/core/ai_gateway.py | Gateway regression tests and VPS 2 local Ollama inference passed; private-network gateway inference and broader provider verification pending | Pending |
| 13 | [AADHI AI Browser](product-requirements.md#13-aadhi-ai-browser) | Partial | services/core/browser_sessions.py, infra/browser | Isolated Chromium fixture passed; public navigation release pending | Pending |
| 14 | [Knowledge, memory and RAG](product-requirements.md#14-knowledge-memory-and-rag) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 15 | [Customer Control Tower](product-requirements.md#15-customer-control-tower) | Partial | services/core/control_tower.py, apps/workspace/account.js | Browser and Control Tower regressions passed; enterprise metrics pending | Pending |
| 16 | [Global AADHI Control Tower](product-requirements.md#16-global-aadhi-control-tower) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 17 | [AADHI Marketplace](product-requirements.md#17-aadhi-marketplace) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 18 | [Business model](product-requirements.md#18-business-model) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 19 | [Payments and billing](product-requirements.md#19-payments-and-billing) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 20 | [Domains and product distribution](product-requirements.md#20-domains-and-product-distribution) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 21 | [UI/UX and branding](product-requirements.md#21-uiux-and-branding) | Partial | apps/workspace | Responsive workspace acceptance; remaining product surfaces pending | Pending |
| 22 | [Multi-tenant architecture](product-requirements.md#22-multi-tenant-architecture) | Partial | services/core/identity.py, services/core/storage.py | API tenant authorization regression coverage; full product isolation assessment pending | Pending |
| 23 | [Authentication and authorization](product-requirements.md#23-authentication-and-authorization) | Partial | services/core/identity.py, apps/workspace/account.js | Session revocation, tenant RBAC, invitations, role changes and team audit verified. Enterprise identity and native browser sign-in remain open. | Pending |
| 24 | [Security architecture](product-requirements.md#24-security-architecture) | Partial | services/core/identity.py, services/core/storage.py | Owner-scoped team audit and access checks verified. Platform-wide audit and production security acceptance remain open. | Pending |
| 25 | [Data privacy and governance](product-requirements.md#25-data-privacy-and-governance) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 26 | [Five-VPS infrastructure](product-requirements.md#26-five-vps-infrastructure) | Partial | docs/deployment.md | VPS 5 integration passed; distributed deployment pending | Pending |
| 27 | [Technical architecture](product-requirements.md#27-technical-architecture) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 28 | [CI/CD and repository management](product-requirements.md#28-cicd-and-repository-management) | Partial | .github/workflows | Hosted and VPS 5 workflows passed; production release validation pending | Pending |
| 29 | [Monitoring, performance and reliability](product-requirements.md#29-monitoring-performance-and-reliability) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 30 | [Backup and disaster recovery](product-requirements.md#30-backup-and-disaster-recovery) | Partial | .github/workflows/aadhi-integration-tests.yml | Logical PostgreSQL recovery is exercised on VPS 5. Cross-host recovery, retention and recovery targets remain open. | Pending |
| 31 | [Notification and support services](product-requirements.md#31-notification-and-support-services) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 32 | [Development status at handover](product-requirements.md#32-development-status-at-handover) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 33 | [Existing repository files to inspect](product-requirements.md#33-existing-repository-files-to-inspect) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 34 | [Immediate development priorities](product-requirements.md#34-immediate-development-priorities) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 35 | [When to configure the remaining VPS servers](product-requirements.md#35-when-to-configure-the-remaining-vps-servers) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 36 | [Testing and acceptance requirements](product-requirements.md#36-testing-and-acceptance-requirements) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 37 | [Definition of done](product-requirements.md#37-definition-of-done) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 38 | [Development reporting format](product-requirements.md#38-development-reporting-format) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 39 | [Decisions requiring my approval](product-requirements.md#39-decisions-requiring-my-approval) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 40 | [Documentation requirements](product-requirements.md#40-documentation-requirements) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 41 | [Final expected outcome](product-requirements.md#41-final-expected-outcome) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 42.1 | [Native AI Browser](product-requirements.md#421-native-ai-browser) | Partial | infra/browser | Secure remote Chromium fixture exists; native distribution pending | Pending |
| 42.2 | [Universal AI Hub](product-requirements.md#422-universal-ai-hub) | Partial | services/core/ai_gateway.py | Configured models exist; BYOK, entitlements and provider coverage pending | Pending |
| 42.3 | [Desktop and computer automation](product-requirements.md#423-desktop-and-computer-automation) | Pending | Linked handoff | Separate authorized desktop runtime pending | Pending |
| 42.4 | [Unified automation architecture](product-requirements.md#424-unified-automation-architecture) | Partial | services/core/runtime.py, services/core/scheduling.py | Shared execution and interval schedules exist; other tool classes and workflows pending | Pending |
| 42.5 | [Independent agent execution](product-requirements.md#425-independent-agent-execution) | Partial | services/core/worker.py, tests/test_scheduling.py | Regression runs a due schedule from the cloud worker after logout; device-dependent workflows pending | Pending |
| 42.6 | [Single integrated product ecosystem](product-requirements.md#426-single-integrated-product-ecosystem) | Partial | apps/workspace, services/core | Hosted preview integrates foundational services; full product integration pending | Pending |
| 42.7 | [Extensibility](product-requirements.md#427-extensibility) | Partial | services/core/agent_factory.py, services/core/ai_gateway.py | Capability and AI routing foundations exist; custom registration interfaces pending | Pending |
| 42.8 | [Scope preservation](product-requirements.md#428-scope-preservation) | Criteria | docs/requirements-traceability.md | Track both handoffs through implementation and acceptance | Pending |
| 43 | [Two primary AADHI products](browser-product-requirements.md#43-two-primary-aadhi-products) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 44 | [Native browser development and distribution](browser-product-requirements.md#44-native-browser-development-and-distribution) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 45 | [Unified AI workspace homepage](browser-product-requirements.md#45-unified-ai-workspace-homepage) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 46 | [Complete universal AI provider catalogue](browser-product-requirements.md#46-complete-universal-ai-provider-catalogue) | Partial | services/core/ai_gateway.py | Configured model routing exists; required providers and modalities pending | Pending |
| 47 | [Intelligent AI model routing](browser-product-requirements.md#47-intelligent-ai-model-routing) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 48 | [AI services without suitable APIs](browser-product-requirements.md#48-ai-services-without-suitable-apis) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 49 | [AI-powered search and contextual browsing](browser-product-requirements.md#49-ai-powered-search-and-contextual-browsing) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 50 | [Dedicated Automation Studio](browser-product-requirements.md#50-dedicated-automation-studio) | Partial | services/core/scheduling.py, apps/workspace/account.js | Recurring schedule journeys passed; visual automation studio pending | Pending |
| 51 | [Agent-to-Agent communication](browser-product-requirements.md#51-agent-to-agent-communication) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 52 | [Customer workspaces and team collaboration](browser-product-requirements.md#52-customer-workspaces-and-team-collaboration) | Partial | apps/workspace/account.js, services/core/identity.py | Team roster, invitations, role changes and access history verified. Broader workspace collaboration remains open. | Pending |
| 53 | [Three deployment models](browser-product-requirements.md#53-three-deployment-models) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 54 | [Complete commercial and revenue model](browser-product-requirements.md#54-complete-commercial-and-revenue-model) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 55 | [Expanded marketplace scope](browser-product-requirements.md#55-expanded-marketplace-scope) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 56 | [Complete Control Tower operational metrics](browser-product-requirements.md#56-complete-control-tower-operational-metrics) | Partial | services/core/control_tower.py | Customer summary coverage; global and expanded metrics pending | Pending |
| 57 | [Additional technical architecture requirements](browser-product-requirements.md#57-additional-technical-architecture-requirements) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 58 | [Browser distribution and domain services](browser-product-requirements.md#58-browser-distribution-and-domain-services) | Pending verification | Linked handoff | Implementation and acceptance evidence need reconciliation | Pending |
| 59 | [Original development roadmap preservation](browser-product-requirements.md#59-original-development-roadmap-preservation) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 60 | [Additional acceptance requirements](browser-product-requirements.md#60-additional-acceptance-requirements) | Criteria | Linked handoff | Applies to overall delivery | Pending |
| 61 | [Final scope and development instruction](browser-product-requirements.md#61-final-scope-and-development-instruction) | Criteria | Linked handoff | Applies to overall delivery | Pending |


## Additional commercial acceptance requirements

The sections above remain the baseline. These rows track the additional acceptance criteria from the updated handover. Use the same PR, screenshot, CI and deployment evidence for an individual capability before marking it accepted.

| Requirement | Status | Evidence or outstanding acceptance |
|---|---|---|
| Full application generation | Partial | Static HTML/CSS/JS source bundles exist. End-to-end frontend, backend, database, API, authentication and business logic acceptance remains open. |
| Live Application Testing Centre | Partial | Application Factory has an isolated static HTML inspector with native controls. The authenticated browser regression covers rendering, isolation and input. Application runtime provisioning, authenticated transactions, automated API/UI/database/integration/security tests and live results remain open. |
| Application lifecycle and trials | Open | Natural-language changes, automatic rebuild/retest, preview refresh, immutable versions, deployment, upgrades, rollback and seven-day environment lifecycle require acceptance across AADHI-hosted and customer-managed targets. |
| 160 functional agents and coordinated execution | Partial | Explicitly registered capabilities use the approved queue. Transaction-capable business roles across generated, existing and hybrid applications, role-by-role coverage, and cross-agent operations require evidence. Trading Agent #160 has separate data, paper-trading, risk and approval gates. |
| Autonomous Agent Testing Centre | Partial | Plans and execution results exist. Provide sample data, customer sandbox and mapping controls, transaction evidence and logs. Demonstrate continuous, scheduled and event-driven runs with approval, retry, recovery, cancellation and emergency stop. |
| Commercial self-service | Open | Demonstrate pre-purchase working previews, independent lifecycle management, separate test and production environments, and gated production activation. |
| Design and release | Partial | Workspace, browser and role-specific work continue in the monorepo. Record responsive screenshots, exact reference comparison, device and CI evidence, deployed revision and known limitations per feature. Universal AI Hub, real Video Studio and paper-trading acceptance remain tracked in the master requirements. |
