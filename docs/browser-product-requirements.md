# AADHI — Additional Mandatory Requirements from the Original AI Platform Browser Plan

This document supplements the previously supplied AADHI Master Requirements, Sections 1–42.

These requirements are derived from the original AI Platform Browser Plan and must be included in the overall product scope.

Do not restart the existing development or remove previously approved requirements.

## 43. Two primary AADHI products

AADHI must operate as one integrated AI ecosystem containing two primary products.

### AADHI AI Browser

The user-facing product for:

- Regular internet browsing.
- AI-powered search.
- Intelligent navigation.
- Contextual webpage assistance.
- Universal AI services.
- Agent creation.
- Browser automation.
- Desktop automation.
- Application creation.
- File analysis.
- Marketplace access.
- Control Tower access.

### AADHI Agent Cloud Platform

The underlying cloud platform responsible for:

- Agent creation.
- Agent hosting.
- Autonomous execution.
- Workflow orchestration.
- Application generation.
- Integration.
- Deployment.
- Monitoring.
- Security.
- Governance.
- Subscription management.
- Monetization.

The browser is the primary user-facing entry point, but cloud-hosted agents must continue operating independently of the browser.

## 44. Native browser development and distribution

AADHI must deliver an actual native desktop browser, not only a web-based browser workspace.

Target operating systems:

- Windows.
- macOS.
- Linux.
- Future Android browser version.
- Future iOS browser version, subject to applicable platform requirements.

The original recommended development approach is:

- Initial desktop browser: Electron and Chromium.
- Full-scale browser: Customized Chromium fork.
- Browser interface: React and TypeScript.
- Browser automation: Playwright and Chrome DevTools Protocol.

These are recommended implementation directions. Evaluate their suitability against the existing repository before introducing major architectural changes.

The native browser must support:

- Tabs.
- Address bar.
- Navigation.
- Back and forward.
- Refresh.
- Search.
- History.
- Downloads.
- Bookmarks.
- Browser permissions.
- Privacy settings.
- Browser profiles.
- AI sidebar.
- Contextual webpage assistance.
- Browser automation.
- Extension compatibility where supported.
- Secure browser updates.
- Chromium security patch management.

The browser should run on the customer's computer, while backend AI services, cloud agents and orchestration run on AADHI infrastructure or approved customer-hosted infrastructure.

Provide a browser distribution portal with:

- Platform-specific installers.
- Installation instructions.
- Release information.
- Version management.
- Secure update delivery.
- Account management.

Installer signing and update integrity verification must be included before public distribution.

Do not consider the existing remote Chromium workspace a replacement for the native desktop browser requirement.

## 45. Unified AI workspace homepage

The browser's new-tab page and AI workspace should provide a unified interface.

Include:

- Search, browse or ask AI.
- Natural-language task entry.
- Manual AI model selection.
- Automatic AI model selection.
- Create an agent.
- Automate work.
- Build an application.
- Explore AI models.
- Analyze files.
- Browse the web.
- Connected AI providers.
- Recent conversations.
- Active workspaces.
- Agent activity.
- Running tasks.
- Completed tasks.
- Failed tasks.
- Pending approvals.
- Control Tower access.

Display actual agent execution status and progress rather than static or sample values.

The experience should be modern, attractive, responsive and consistent with AADHI branding.

## 46. Complete universal AI provider catalogue

Preserve all AI providers and provider categories identified in the original plan.

1. OpenAI.
2. Anthropic Claude.
3. Google Gemini.
4. Microsoft Azure AI and Azure OpenAI.
5. AWS Bedrock.
6. DeepSeek.
7. Meta Llama.
8. Mistral AI.
9. xAI Grok.
10. Perplexity.
11. Hugging Face.
12. Ollama.
13. ElevenLabs.
14. Stability AI.
15. Custom AI providers and customer-specific models.

The platform must remain extensible so additional AI providers can be introduced without redesigning the entire application.

Support:

- Reasoning.
- Conversational AI.
- Coding.
- Document analysis.
- Image understanding.
- Image generation.
- Voice generation.
- Speech recognition.
- Research.
- AI-powered search.
- Multimodal AI.
- Local AI execution.
- Enterprise AI services.
- Customer-specific models.

Provider capabilities must be accurately represented.

Do not assume every AI provider offers all capabilities or unrestricted API access.

## 47. Intelligent AI model routing

Users must be able to select their preferred AI model manually or allow AADHI to automatically select a suitable model.

Automatic routing should consider:

- Task requirements.
- Model capabilities.
- Customer permissions.
- Provider availability.
- Response quality.
- Cost.
- Latency.
- Data privacy requirements.
- Customer subscription.
- Approved usage limits.

Support authorized fallback models when a selected model is unavailable.

Do not silently send confidential customer data to an unauthorized provider.

Provide a connected AI provider dashboard showing:

- Provider name.
- Connection status.
- Available models.
- Supported capabilities.
- Usage.
- Cost where available.
- Configuration status.

Support the three original AI access models:

1. Bring Your Own Key.
2. AADHI-provided AI subscriptions and consumption-based services.
3. Private and customer-hosted AI models.

## 48. AI services without suitable APIs

Some AI services may not provide a suitable public API.

Where permitted, customers should be able to access these services through their official websites within the AADHI browser.

Requirements:

- Respect provider terms and conditions.
- Respect authentication requirements.
- Do not bypass subscription restrictions.
- Do not bypass access controls.
- Do not extract unauthorized credentials.
- Clearly distinguish website access from native API integration.

Customers should be able to use authorized AI services from the unified browser even when direct API integration is unavailable.

## 49. AI-powered search and contextual browsing

The AADHI browser must provide:

- Regular web search.
- AI-assisted search.
- Webpage understanding.
- Page summarization.
- Contextual questions about the current webpage.
- Relevant information extraction.
- Intelligent navigation assistance.
- Research assistance.
- Information comparison.
- AI-generated explanations.
- Authorized browser actions.

AI-generated answers based on external information should include appropriate source references.

The AI assistant should understand the active browsing context when authorized by the user.

Website content must be treated as untrusted information.

## 50. Dedicated Automation Studio

Provide a dedicated Automation Studio in addition to Agent Studio.

Agent Studio focuses on creating and configuring agents.

Automation Studio focuses on creating, configuring and executing workflows using those agents and available tools.

Support:

- Browser automation.
- Desktop automation.
- API automation.
- Database automation.
- File automation.
- Scheduled automation.
- Event-based automation.
- Conditional automation.
- Multi-agent automation.
- Application generation.
- Deployment automation.
- Self-recovery.

Provide:

- Natural-language workflow creation.
- Visual workflow configuration.
- Trigger configuration.
- Action configuration.
- Dependency management.
- Conditional execution.
- Input and output mapping.
- Approval checkpoints.
- Retry configuration.
- Execution history.
- Workflow versioning.
- Workflow testing.
- Deployment and activation.

Database operations must use authorized permissions and preserve applicable business rules.

## 51. Agent-to-Agent communication

Implement an extensible Agent-to-Agent communication framework.

Support A2A-compatible communication where appropriate.

Agents must be capable of:

- Discovering authorized agent capabilities.
- Delegating tasks.
- Exchanging structured information.
- Sharing approved execution context.
- Returning task results.
- Reporting execution status.
- Coordinating dependencies.
- Handling failures.
- Collaborating across workflows.

Use shared identity, permissions, audit and tenant isolation.

MCP should support authorized tool and connector integration.

A2A and MCP must complement the existing orchestration architecture rather than unnecessarily replacing working components.

## 52. Customer workspaces and team collaboration

Provide customer-specific workspaces.

Support:

- Individual workspaces.
- Team workspaces.
- Business workspaces.
- Enterprise workspaces.
- Shared agents.
- Shared workflows.
- Shared applications.
- Shared knowledge bases.
- User invitations.
- Role-based collaboration.
- Ownership management.
- Permission management.
- Approval workflows.
- Activity history.

Users must only access resources authorized for their workspace and tenant.

## 53. Three deployment models

Support all three deployment models from the original architecture.

### Shared SaaS

Multiple customers use AADHI-hosted infrastructure with strong tenant isolation.

### Dedicated enterprise cloud

Enterprise customers receive dedicated infrastructure or isolated cloud environments managed by AADHI.

### Customer-hosted private deployment

AADHI services, agents and applications run within authorized customer-owned infrastructure.

Support customer-specific domains, enterprise identity integration, private connectivity and applicable licensing.

The existing five VPS servers are the initial infrastructure, not the maximum future platform capacity.

## 54. Complete commercial and revenue model

The seven-day trial is not the only free-access model.

AADHI must support the following commercial offerings.

### Free browser

- Regular internet browsing.
- Limited AI usage.
- Access to eligible free features.
- No unrestricted paid AI consumption.

### Seven-day trial

- Evaluation of eligible advanced platform capabilities.
- Trial agents and applications.
- Controlled usage.
- Automatic expiry.
- Upgrade options.

### Professional subscription

- Advanced AI services.
- Personal productivity.
- Browser automation.
- Eligible agent capabilities.
- Configurable usage allowances.

### Business subscription

- Business agents.
- Business workflows.
- Team collaboration.
- Application generation.
- Enterprise system integrations where authorized.
- Business monitoring and reporting.

### Enterprise subscription and licensing

- Dedicated environments.
- Private deployment.
- Enterprise SSO.
- Advanced governance.
- Enterprise security.
- Customer-specific licensing.
- Support agreements.

### AI consumption revenue

Support token-based, request-based and service-based charging where applicable.

### Marketplace revenue

Support configurable commissions on eligible third-party agents, applications and services.

### Custom deployment revenue

Support one-time implementation and deployment charges.

### Managed services revenue

Support recurring maintenance, monitoring, operational support and managed service charges.

All pricing, plan limits, commission percentages and commercial terms must remain configurable until approved.

Do not activate live payments without authorization.

## 55. Expanded marketplace scope

The AADHI Marketplace must include more than agents and applications.

Support discovery and installation of:

- AI services.
- AI models where applicable.
- Agents.
- Applications.
- Connectors.
- Integration templates.
- Automation templates.
- Workflow templates.
- Reusable business solutions.

Support third-party publishers subject to security review, licensing and commercial approval.

Marketplace offerings must disclose capabilities, required permissions, compatibility, pricing and usage requirements.

## 56. Complete Control Tower operational metrics

Expand both Customer Control Tower and Global Control Tower to include:

- Deployed agents.
- Active agents.
- Tasks executed today.
- Task execution volume over time.
- Execution success rate.
- Failure rate.
- Running tasks.
- Completed tasks.
- Retrying tasks.
- Pending approvals.
- Average execution duration.
- AI consumption.
- Operational costs.
- Agent performance.
- Business outcomes.
- Resource utilization.
- Customer-specific usage.
- Security events.

All metrics must be calculated from actual persisted execution data.

Illustrative dashboard values from the original plan must not be treated as real operational data or hardcoded production metrics.

Provide domain-level and tool-level permission management.

Support emergency stop for individual agents, workflows, tenants and authorized platform-wide operations.

## 57. Additional technical architecture requirements

Preserve the following architectural capabilities identified in the original plan:

- Chromium browser engine.
- Electron-based initial desktop browser where suitable.
- Customized Chromium fork as a full-scale browser option.
- React and TypeScript browser UI.
- Python FastAPI backend.
- LiteLLM and custom model routing where appropriate.
- LangGraph and custom agent runtime where appropriate.
- Temporal or equivalent durable workflow execution.
- Playwright.
- Chrome DevTools Protocol.
- A2A.
- MCP.
- REST APIs.
- PostgreSQL.
- Redis where justified.
- pgvector or Qdrant.
- Object storage.
- Secure secrets vault.
- Durable event queue.
- Keycloak or compatible OIDC identity services.
- HashiCorp Vault or equivalent secrets management.
- Docker.
- Kubernetes when scale and operational requirements justify it.
- OpenTelemetry.
- Grafana.
- Traefik or NGINX.
- Payment provider abstraction.

These technologies represent the original recommended architecture.

Do not unnecessarily replace the existing validated implementation solely to adopt a named technology.

Equivalent components are acceptable when they satisfy the actual functional, security, reliability and scalability requirements.

## 58. Browser distribution and domain services

Preserve the previously agreed AADHI domains:

- aadhi.io.
- aadhi.online.
- aadhi.shop.

In addition to the existing proposed service endpoints, provide logical services for:

- Browser downloads.
- Browser account management.
- Universal AI services.
- Agent Studio.
- Automation Studio.
- Marketplace.
- Control Tower.
- Platform APIs.
- Customer workspaces.
- Customer-generated applications.

Possible additional subdomains include:

- browser.aadhi.io.
- ai.aadhi.io.

These additional subdomains are proposed options, not approved DNS changes.

The final routing must remain consistent with the agreed three-domain strategy.

Do not change live DNS without authorization.

## 59. Original development roadmap preservation

Maintain the following major development workstreams:

### Phase 1 — AI Browser Foundation

Native Chromium-based browser, tabs, navigation, AI sidebar, authentication and AI Gateway.

### Phase 2 — Agent Automation

Browser automation, desktop automation, agent runtime, scheduling, task execution and connectors.

### Phase 3 — Control Tower

Monitoring, approvals, security, audit, permissions and multi-tenant management.

### Phase 4 — Agent Factory and Application Factory

Natural-language agent creation, application generation, testing and automated deployment.

### Phase 5 — AI Marketplace and Commercial Platform

Third-party AI services, agents, connectors, templates, subscriptions and consumption billing.

### Phase 6 — Enterprise Platform

Custom domains, dedicated enterprise cloud, private deployment, enterprise SSO, scalability and governance.

The phases may be implemented in parallel where dependencies and security permit.

Do not remove a workstream merely because it is not part of the immediate development milestone.

## 60. Additional acceptance requirements

Before considering the complete AADHI product ready, validate:

- Native browser installation and operation.
- Browser navigation and compatibility.
- Browser security update mechanism.
- AI sidebar and contextual assistance.
- Manual and automatic model selection.
- Authorized multi-provider AI integration.
- Website-based access to eligible AI services.
- Browser automation.
- Desktop automation.
- Agent-to-Agent communication.
- Team collaboration.
- Automation Studio.
- Free browser entitlement.
- Seven-day trial entitlement.
- Professional subscription.
- Business subscription.
- Enterprise subscription.
- Dedicated enterprise deployment.
- Marketplace installation.
- Accurate usage and cost reporting.
- Control Tower execution metrics.
- Secure application deployment.
- Independent cloud agent execution.

Record actual test results and known limitations.

Do not mark any requirement as implemented solely because its design, interface or documentation exists.

## 61. Final scope and development instruction

The complete AADHI scope consists of:

- Original AADHI Master Requirements, Sections 1–41.
- AI Platform Browser Plan scope clarification, Section 42.
- Additional original browser plan requirements, Sections 43–61.
- All 159 agent roles in the existing GitHub catalogue.
- Support for additional custom agents.
- Existing validated architecture and implementation.

Maintain a consolidated requirement traceability matrix.

For every requirement, track:

- Requirement ID.
- Requirement description.
- Implementation status.
- Source files.
- Dependencies.
- Test coverage.
- Actual test results.
- GitHub commit references.
- Deployment status.
- Outstanding blockers.

Repository:

https://github.com/aadhim-lab/aadhi-platform

Continue development using the existing source code and VPS 5 CI runner.

Do not restart development from scratch.

Perform actual implementation, testing, debugging and GitHub commits.

Request additional VPS access only when required for actual integration and deployment.

Preserve all existing validated functionality.

The final objective is to deliver a complete AI-native browser and autonomous Agent Cloud Platform, not merely an AI chatbot, browser automation tool or static agent dashboard.