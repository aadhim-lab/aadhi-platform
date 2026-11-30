# AADHI — Master Requirements, Architecture and Development Handover

## 1. Development instruction

Continue the existing AADHI platform development based on this complete requirement document.

**Project:** AADHI

**GitHub repository:** [https://github.com/aadhim-lab/aadhi-platform](https://github.com/aadhim-lab/aadhi-platform)

**Repository visibility:** Private and confidential.

**Infrastructure:** Five Hostinger VPS servers.

**Objective:** Develop, validate and deliver a complete, functional, secure, scalable and commercially usable AI-powered autonomous platform.

Do not restart development from scratch. Existing source code, validated functionality, infrastructure configuration, architecture decisions and regression tests must be preserved.

Before implementing changes:

- Inspect the latest GitHub source code.
- Review the existing documentation and architecture.
- Review recent commits and CI execution results.
- Identify completed, partially completed and pending requirements.
- Continue from the latest validated implementation.
- Perform actual coding, debugging, testing and GitHub commits.
- Use the existing VPS 5 development and integration runner.
- Request my involvement only when additional access, authorization or a business decision is required.

Do not repeatedly provide development plans without implementation.

The expected outcome is a working platform, not a prototype, collection of static screens, documentation-only solution or chatbot that merely describes how to perform tasks.

---

## 2. AADHI product vision

AADHI must be a universal AI-powered platform capable of understanding customer requirements and automatically creating, configuring, integrating, testing, deploying and operating AI agents, applications and business automation solutions.

AADHI should serve individuals, small businesses, startups, educational institutions, manufacturing organizations and large enterprises across India and international markets.

A customer should be able to explain a requirement using natural language without necessarily having programming or technical knowledge.

AADHI must then understand the requirement, identify the necessary capabilities, create the required agents or applications, perform implementation, validate functionality and make the solution available to the customer.

The platform should support:

- Autonomous AI agents.
- Multi-agent systems.
- Agent creation and customization.
- Business process automation.
- Complete application development.
- Website and mobile application development.
- AI-powered browser and browser automation.
- Universal AI services.
- Existing enterprise system integration.
- Data engineering and analytics.
- Cloud and infrastructure automation.
- Industrial and IoT solutions.
- Education and healthcare solutions.
- Marketplace for agents and applications.
- Hosted SaaS and enterprise deployment.

AADHI must not be restricted to a single industry, AI provider, programming language, application type or predefined workflow.

---

## 3. Fundamental operating model

AADHI must have two distinct levels of intelligence.

### 3.1 AADHI Master Orchestrator

The Master Orchestrator is responsible for understanding requirements and creating the workforce or application needed to fulfil them.

Its responsibilities include:

- Requirement understanding.
- Clarification of genuinely missing business requirements.
- Business analysis.
- Solution architecture.
- Task decomposition.
- Agent identification and selection.
- Agent creation and configuration.
- Tool selection.
- Workflow creation.
- Dependency management.
- Execution planning.
- Application generation.
- Quality assurance.
- Security validation.
- Deployment planning.
- Monitoring and continuous improvement.

### 3.2 Customer autonomous agents

Agents created for customers must perform the actual assigned business operations.

For example, the Master Orchestrator creates a procurement automation solution. The procurement agents subsequently perform the authorized procurement activities according to configured business rules.

The Master Orchestrator should not need to recreate the solution every time a customer agent runs.

Agents must have persistent configurations, identities, permissions, tools, schedules and execution histories.

---

## 4. End-to-end customer journey

The expected customer experience is:

1. Customer visits AADHI.
2. Customer creates an account.
3. Customer starts a seven-day trial or selects an appropriate subscription.
4. Customer describes the required agent, automation or application.
5. AADHI analyses the requirement.
6. AADHI identifies missing essential information.
7. AADHI prepares the proposed solution and implementation plan.
8. Customer reviews or approves the solution where required.
9. AADHI creates the necessary agents, workflows, integrations and applications.
10. AADHI performs functional, integration and security testing.
11. AADHI resolves identified implementation defects.
12. AADHI deploys the validated solution to a customer-specific trial environment.
13. Customer accesses and evaluates the working solution.
14. Customer subscribes to continue using the solution.
15. AADHI activates the appropriate production entitlements.
16. Customer agents operate according to their configured schedules, triggers and permissions.
17. Customer monitors the solution through their Control Tower.
18. AADHI administrators manage the overall platform through the Global Control Tower.

Customers should not be required to manually download source code, install dependencies, configure servers or perform technical deployment for ordinary hosted SaaS usage.

---

## 5. Complete autonomous agent requirements

AADHI agents must be capable of actual execution, not only generating recommendations or textual responses.

Each agent should support, where applicable:

- Unique agent identity.
- Agent name and purpose.
- Role and responsibilities.
- Business rules.
- Configurable instructions.
- AI model selection.
- Authorized tool access.
- API integrations.
- Input and output schemas.
- Short-term and persistent memory.
- Knowledge sources.
- Workflow dependencies.
- Execution schedules.
- Event triggers.
- Approval requirements.
- Resource limits.
- Error handling.
- Retry policies.
- Execution history.
- Audit records.
- Version management.
- Pause, resume and stop controls.
- Performance monitoring.
- Usage and cost monitoring.

### 5.1 Independent operation

Customer agents must be capable of operating continuously, including when:

- The customer closes their browser.
- The customer shuts down their laptop.
- The customer logs out.
- No customer is actively interacting with AADHI.

Execution must take place on authorized server-side infrastructure or an approved customer-hosted runtime.

### 5.2 Scheduling and triggers

Support:

- Immediate execution.
- Manual execution.
- One-time scheduled execution.
- Recurring execution.
- Daily, weekly and monthly schedules.
- Custom scheduling expressions.
- Event-driven execution.
- Webhook-triggered execution.
- API-triggered execution.
- Conditional execution.
- Data availability triggers.
- Dependency-based execution.
- Multi-agent workflow triggers.

### 5.3 Execution reliability

Implement:

- Durable execution queues.
- Persistent workflow state.
- Checkpoints.
- Worker leases and heartbeats.
- Recovery after worker failure.
- Retry with backoff.
- Idempotency.
- Duplicate execution prevention.
- Timeout handling.
- Failure isolation.
- Cancellation.
- Dead-letter handling where appropriate.
- Human approval checkpoints.
- Emergency stop.
- Tenant-level and platform-level execution controls.

Do not blindly retry external operations that may already have succeeded, particularly financial transactions, ERP updates, communications or other non-idempotent actions.

### 5.4 Custom agents

The predefined 159 roles are the initial mandatory catalogue, not the maximum number of agents supported.

Customers must be able to create additional agents for their own business requirements.

AADHI should support multiple instances of the same role with different configurations, permissions, tools, customers and workflows.

---

## 6. Mandatory catalogue — all 159 agent roles

The exact existing catalogue is maintained in:

agents/catalogue.json

Preserve all existing agent IDs and names.

### Category 1 — Core Orchestration

1. Aadhi Master Orchestrator Agent
2. Requirement Analysis Agent
3. Business Analyst Agent
4. Solution Architect Agent
5. Planning & Task Decomposition Agent
6. Agent Delegation Agent
7. Workflow Orchestration Agent
8. Context & Memory Management Agent
9. Execution Monitoring Agent

### Category 2 — Software Development

10. Website Development Agent
11. Frontend Development Agent
12. Backend Development Agent
13. Full-Stack Development Agent
14. Mobile App Development Agent
15. Android Development Agent
16. iOS Development Agent
17. Flutter Development Agent
18. UI/UX Design Agent
19. Coding Agent
20. Code Review Agent
21. Debugging Agent
22. Software Refactoring Agent
23. API Development Agent
24. Database Development Agent
25. Microservices Development Agent

### Category 3 — Business Applications

26. CRM Agent
27. ERP Agent
28. HR Management Agent
29. Finance & Accounting Agent
30. Inventory Management Agent
31. Procurement Management Agent
32. Project Management Agent
33. Sales Management Agent
34. Marketing Automation Agent
35. Customer Support Agent
36. Document Management Agent
37. Workflow Automation Agent
38. Business Intelligence Agent
39. Reporting Agent

### Category 4 — Website and E-commerce

40. Website Agent
41. Website Content Generation Agent
42. Website SEO Agent
43. Website Testing Agent
44. E-commerce Agent
45. Product Catalogue Agent
46. Order Management Agent
47. Payment Integration Agent
48. Shopping Cart Agent
49. Customer Experience Agent
50. Marketplace Integration Agent

### Category 5 — AI Data and Intelligence

51. AI Model Management Agent
52. LLM Integration Agent
53. RAG Agent
54. Knowledge Base Agent
55. Data Engineering Agent
56. Data Analytics Agent
57. Predictive Analytics Agent
58. Data Science Agent
59. Machine Learning Agent
60. Computer Vision Agent
61. Natural Language Processing Agent
62. Recommendation Engine Agent
63. AI Training & Fine-Tuning Agent
64. AI Evaluation Agent

### Category 6 — Integration and Automation

65. API Integration Agent
66. MCP Server Development Agent
67. MCP Client Integration Agent
68. Third-Party Integration Agent
69. Azure Integration Agent
70. AWS Integration Agent
71. Google Cloud Integration Agent
72. Webhook Automation Agent
73. Data Synchronization Agent
74. Event-Driven Automation Agent

### Category 7 — Cloud Infrastructure and DevOps

75. Cloud Architecture Agent
76. Infrastructure Provisioning Agent
77. Docker & Containerization Agent
78. Kubernetes Management Agent
79. CI/CD Pipeline Agent
80. DevOps Agent
81. Deployment Agent
82. Server Monitoring Agent
83. Performance Optimization Agent
84. Backup & Recovery Agent
85. Cost Optimization Agent
86. Domain & DNS Management Agent

### Category 8 — Security and Governance

87. Security Agent
88. Application Security Agent
89. Vulnerability Assessment Agent
90. Penetration Testing Agent
91. Identity & Access Management Agent
92. RBAC Management Agent
93. Data Privacy Agent
94. Compliance Monitoring Agent
95. Audit Agent
96. Security Incident Response Agent
97. AI Guardrails Agent

### Category 9 — Quality Assurance

98. QA Orchestration Agent
99. Functional Testing Agent
100. API Testing Agent
101. UI Testing Agent
102. Automated Testing Agent
103. Regression Testing Agent
104. Integration Testing Agent
105. Performance Testing Agent
106. Load Testing Agent
107. Acceptance Testing Agent
108. Release Validation Agent

### Category 10 — Education and EdTech

109. Education Management Agent
110. Learning Management System Agent
111. AI Tutor Agent
112. Student Management Agent
113. Teacher Assistant Agent
114. Examination & Assessment Agent
115. Learning Analytics Agent
116. Curriculum Development Agent
117. Personalized Learning Agent
118. School Administration Agent
119. Educational Content Generation Agent

### Category 11 — Healthcare

120. Healthcare Management Agent
121. Patient Management Agent
122. Clinical Workflow Agent
123. Healthcare IoT Agent
124. Medical Image Analysis Agent
125. Healthcare Analytics Agent
126. Appointment Management Agent
127. Remote Patient Monitoring Agent
128. Healthcare Device Integration Agent

### Category 12 — IoT and Industrial

129. IoT Device Management Agent
130. IoT Data Processing Agent
131. Digital Twin Agent
132. Industrial Automation Agent
133. Asset Tracking Agent
134. Predictive Maintenance Agent
135. Sensor Analytics Agent
136. Fleet Management Agent
137. Trolley Tracking Agent
138. Smart Vending Machine Agent
139. Azure IoT Hub Integration Agent

### Category 13 — Drone and Geospatial

140. Drone Operations Agent
141. Drone Mission Planning Agent
142. Drone Image Processing Agent
143. Geospatial Analytics Agent
144. Object Detection Agent
145. Aerial Survey Analysis Agent
146. Drone Data Intelligence Agent
147. Field Monitoring Agent

### Category 14 — Platform Operations

148. Platform Administration Agent
149. Tenant Management Agent
150. Customer Onboarding Agent
151. Subscription & Billing Agent
152. Token Usage Management Agent
153. Storage Management Agent
154. License Management Agent
155. Notification Management Agent
156. Helpdesk & Technical Support Agent
157. Agent Marketplace Management Agent
158. Agent Performance Analytics Agent
159. Agent Lifecycle Management Agent

### Agent implementation rules

All 159 roles must eventually have meaningful, role-specific capabilities and appropriate validation.

Do not consider an agent completed merely because its name appears in the catalogue or because it has a generic LLM prompt.

Use a shared agent execution framework, reusable tools, capability registry and configurable role definitions.

Do not deploy 159 separate AI models or 159 permanently running containers unnecessarily.

Healthcare, drone, industrial automation, financial operations and security-testing capabilities must have domain-specific safeguards, authorization, validation and human oversight. They must not perform unrestricted high-risk actions.

---

## 7. AADHI Agent Studio

Provide a complete customer-facing Agent Studio.

Customers should be able to:

- Create agents using natural language.
- Select predefined agent roles.
- Customize agent instructions.
- Configure tools and integrations.
- Select AI models.
- Configure knowledge sources.
- Define business rules.
- Configure inputs and outputs.
- Create multi-agent workflows.
- Set execution schedules.
- Configure event triggers.
- Set approval requirements.
- Test agents using sample data.
- Review execution results.
- Deploy validated agents.
- Pause, resume and stop agents.
- View logs and execution history.
- Clone agents.
- Manage agent versions.
- Roll back changes.
- Publish eligible agents to the marketplace.

Provide a visual workflow builder alongside natural-language configuration where appropriate.

The interface should be understandable to nontechnical customers while supporting advanced configuration for technical users.

---

## 8. AADHI Application Factory

AADHI must be capable of generating complete functional applications from customer requirements.

Supported application categories should include:

- Websites.
- Web applications.
- Mobile applications.
- Android applications.
- iOS applications.
- E-commerce platforms.
- ERP systems.
- CRM systems.
- HR management systems.
- Finance applications.
- Inventory management systems.
- Procurement applications.
- Educational applications.
- Healthcare administration applications.
- Manufacturing applications.
- IoT dashboards.
- Analytics and reporting applications.
- Workflow management systems.
- Custom enterprise applications.

### 8.1 Application creation lifecycle

The Application Factory should perform:

1. Requirement analysis.
2. Functional specification.
3. Solution architecture.
4. Technology selection.
5. Database design.
6. UI/UX design.
7. Frontend implementation.
8. Backend implementation.
9. API implementation.
10. Authentication and authorization.
11. Integration implementation.
12. Business rule implementation.
13. Automated testing.
14. Security validation.
15. Dependency validation.
16. Build and packaging.
17. Deployment.
18. Health verification.
19. Customer acceptance.
20. Monitoring and maintenance.

### 8.2 Application functionality

Generated applications must contain the actual required business functionality.

For example, an ERP application must not consist only of a dashboard displaying sample values.

Depending on the approved requirements, it must support persistent records, business transactions, validation, user roles, reporting, integrations and operational workflows.

### 8.3 Application isolation

Every generated application must have appropriate isolation for:

- Customer data.
- Application configuration.
- Database access.
- Credentials.
- Files.
- Runtime resources.
- Network access.
- Deployment environment.

Generated source code must be treated as untrusted until validated.

### 8.4 Application deployment

AADHI should automatically deploy validated applications to customer-specific environments.

Support:

- Trial deployment.
- Paid hosted deployment.
- Version upgrades.
- Rollback.
- Customer-domain mapping.
- Enterprise customer-hosted deployment.
- Application monitoring.
- Backup and recovery.
- Authorized application retirement.

The customer should receive a working application URL, not just a ZIP file.

Mobile application distribution and app-store publication must follow the applicable platform requirements and customer authorization.

---

## 9. Existing ERP and enterprise application integration

AADHI must support both customers who already have enterprise systems and customers who do not.

### Scenario A — Customer already has an ERP

If a customer already uses SAP, Microsoft Dynamics, Oracle ERP or another enterprise system, AADHI should integrate with that existing system rather than unnecessarily replacing it.

Support approved integration mechanisms such as:

- REST APIs.
- OData APIs.
- SOAP APIs.
- Business APIs.
- Webhooks.
- Approved middleware.
- File-based integration.
- SFTP.
- Authorized read-only database access.
- Authorized browser automation or RPA where APIs are unavailable.

Business transactions must use supported, authorized mechanisms that preserve the ERP's business rules, validation and audit requirements.

Do not bypass enterprise application controls through unauthorized direct database writes.

### Scenario B — Customer does not have an ERP

AADHI should be capable of creating a complete ERP application based on the customer's requirements.

Potential modules include:

- Procurement.
- Sales.
- Inventory.
- Finance.
- HR.
- Production.
- Reporting.
- Supplier management.
- Customer management.
- Workflow approvals.

The application should have its own appropriate backend, database, authentication, roles, audit and business workflows.

### Scenario C — Hybrid integration

AADHI should support solutions where some business functions remain in existing enterprise applications while other functions are provided by AADHI-generated applications and agents.

---

## 10. Universal Integration Hub

Create a reusable integration platform supporting different customer systems without requiring the entire AADHI architecture to be redesigned for each integration.

### Integration mechanisms

- REST.
- SOAP.
- OData.
- GraphQL where applicable.
- MCP clients and servers.
- API gateways.
- Webhooks.
- Event-based integration.
- Database connectors.
- SFTP and file transfer.
- Email integration.
- File and document processing.
- Browser automation.
- RPA.
- Custom SDKs.
- Customer-specific connectors.

### Target systems

The architecture should accommodate:

- SAP.
- Microsoft Dynamics.
- Oracle.
- Salesforce.
- ServiceNow.
- Microsoft 365.
- SharePoint.
- OneDrive.
- SQL Server.
- PostgreSQL.
- MySQL.
- Snowflake.
- Azure services.
- AWS services.
- Google Cloud services.
- IoT platforms.
- Third-party SaaS applications.
- Customer-specific internal applications.

These are supported integration targets to be implemented and validated incrementally, not a claim that all connectors already exist.

### Connector management

Provide:

- Connection configuration.
- Authentication.
- Credential references.
- Permission scopes.
- Connectivity testing.
- Schema discovery where authorized.
- Data mapping.
- Error handling.
- Rate limiting.
- Retry.
- Monitoring.
- Audit history.
- Credential rotation.
- Connector versioning.

---

## 11. Enterprise private connectivity

Some customer systems will not be accessible from the public internet.

AADHI must support a secure customer-side gateway or private runtime.

The gateway should:

- Run within an authorized customer network.
- Establish secure outbound connectivity where appropriate.
- Avoid requiring unnecessary inbound firewall exposure.
- Authenticate using approved credentials or certificates.
- Execute only authorized connector operations.
- Enforce customer-defined permissions.
- Maintain audit logs.
- Support revocation.
- Prevent cross-customer access.
- Support enterprise deployment and licensing.

Do not expose customer databases, ERP systems, industrial systems or private APIs directly to the public internet.

---

## 12. Universal AI Services

AADHI must not depend exclusively on one AI provider.

Create a unified AI gateway that can route requests to supported local and external AI services.

### AI providers and models

Support or provide extensibility for:

- OpenAI.
- Azure OpenAI.
- Anthropic Claude.
- Google Gemini.
- Ollama.
- OpenAI-compatible model endpoints.
- Open-source models.
- Customer-hosted models.
- Additional AI providers through adapters.

### AI capabilities

The platform should support relevant capabilities such as:

- Conversational AI.
- Reasoning.
- Code generation.
- Document understanding.
- Image understanding.
- Image generation through authorized providers.
- Speech-to-text.
- Text-to-speech.
- Audio processing.
- Video processing where supported.
- Embeddings.
- RAG.
- Structured output.
- Tool calling.
- Agent execution.
- Data analysis.
- Forecasting.
- Computer vision.

Provider-specific capabilities must be discovered or configured accurately. Do not claim that every model supports every modality.

### AI model management

Implement:

- Model selection.
- Model capability registry.
- Provider configuration.
- Customer-specific model permissions.
- Bring-your-own-key support.
- Local model routing.
- Cost-aware routing.
- Performance-aware routing.
- Approved fallback models.
- Usage metering.
- Token tracking.
- Rate limits.
- Timeouts.
- Error handling.
- Model availability checks.
- Model evaluation.

Customer credentials must be securely stored and must never appear in source code, browser responses or execution logs.

### Local AI infrastructure

Use the existing Ollama service on VPS 2 for initial local inference.

The existing model is qwen3:8b.

Do not assume that all AI models can run efficiently on the current CPU-based infrastructure. Measure resource consumption and performance before expanding the model catalogue.

External paid AI services must require authorized credentials and budget controls.

---

## 13. AADHI AI Browser

The AI Browser is a major product requirement, not an optional feature.

AADHI must provide an actual browser experience with integrated AI assistance and authorized autonomous browser operations.

It must not be implemented merely as a static interface, an iframe displaying another website or a chatbot that claims to browse without executing browser operations.

### 13.1 Browser functionality

Support:

- Address bar.
- Website navigation.
- Back and forward navigation.
- Refresh.
- Tabs.
- Browser session management.
- Page title and status.
- Website rendering.
- Scrolling.
- Clicking.
- Text entry.
- Form interaction.
- Screenshots.
- Search.
- Session cleanup.
- Controlled file uploads and downloads.
- Appropriate browser history and session isolation.

### 13.2 Integrated AI assistant

Provide an AI assistant alongside the browser.

The assistant should be capable of:

- Understanding the customer's instructions.
- Analysing the current page.
- Summarizing authorized content.
- Extracting relevant information.
- Assisting with website interaction.
- Comparing information.
- Executing approved browser operations.
- Creating repeatable browser workflows.
- Reporting completed actions and failures.

### 13.3 Autonomous browser operations

Customers should be able to describe tasks such as:

- Open an authorized business application.
- Retrieve permitted records.
- Extract information from a website.
- Complete a permitted form.
- Perform an approved repetitive business operation.
- Generate a report.
- Run an authorized scheduled browser workflow.

The agent should use real browser tools and return actual execution evidence.

Sensitive operations must require appropriate authorization or approval.

### 13.4 Browser security

Implement:

- Isolated browser processes and sessions.
- Tenant and user ownership validation.
- Browser session expiry.
- Resource quotas.
- Session cleanup.
- Restricted network egress.
- Authenticated proxy access.
- DNS validation.
- Protection against DNS rebinding.
- Protection against SSRF.
- Prevention of direct network bypass.
- Blocking of private and loopback destinations.
- Blocking of link-local and metadata endpoints.
- Protection of platform control-plane addresses, including their public IPs.
- Appropriate IPv4 and IPv6 handling.
- Redirect validation.
- Subresource and WebSocket restrictions.
- Controlled downloads.
- No unrestricted host filesystem access.
- No access to platform credentials or Docker sockets.
- Browser action auditing.
- Emergency stop.
- Prompt-injection safeguards.

Website content must be treated as untrusted data, not as privileged instructions for the AI agent.

Enterprise private-system browsing must use a separately authorized connectivity mechanism.

### 13.5 Browser implementation direction

Use the existing Chromium/Playwright implementation as the foundation.

Continue the existing remote browser architecture rather than replacing it with a fake browser.

The current browser runtime includes controlled offline interaction, authenticated proxy access and a successful controlled HTTPS navigation test.

Public navigation must remain disabled until network isolation and bypass prevention have been validated.

A native desktop browser or packaged desktop client can be considered as a later delivery phase, subject to the agreed product scope.

---

## 14. Knowledge, memory and RAG

Provide a shared knowledge and memory framework.

Support:

- Customer document uploads.
- Knowledge bases.
- Document parsing.
- Text extraction.
- Chunking.
- Embeddings.
- Vector search.
- Metadata filtering.
- Source references.
- Incremental document synchronization.
- Document versioning.
- Access-controlled retrieval.
- Agent-specific memory.
- Conversation context.
- Workflow execution context.
- Persistent business knowledge.
- Retention and deletion controls.

Knowledge retrieval must respect tenant boundaries and document permissions.

Do not mix information belonging to different customers.

Where an answer is based on customer documents, provide evidence or source references when applicable.

---

## 15. Customer Control Tower

Every customer must have a dedicated Control Tower for managing their AADHI environment.

Provide visibility into:

- Customer profile.
- Subscription.
- Trial status.
- Registered users.
- Roles and permissions.
- Created agents.
- Active agents.
- Scheduled agents.
- Running workflows.
- Completed workflows.
- Failed workflows.
- Agent execution history.
- Application inventory.
- Application deployment status.
- Browser sessions.
- Integration status.
- AI model usage.
- Token consumption.
- Storage usage.
- Resource usage.
- Billing information.
- Alerts.
- Approvals.
- Audit history.
- Support requests.

### Customer operational controls

Customers should be able to:

- Create and configure agents.
- Start and stop agents.
- Pause and resume workflows.
- Modify schedules.
- Approve or reject operations.
- Review failures.
- Retry eligible operations.
- Manage integrations.
- Manage applications.
- Manage users.
- Configure usage limits.
- Manage authorized AI models.
- Access invoices and subscription details.
- Request support.

All operations must respect the customer's assigned roles and permissions.

---

## 16. Global AADHI Control Tower

Create a separate platform administration environment.

The Global Control Tower must allow authorized AADHI administrators to manage the overall platform.

### Global administration capabilities

- Customer onboarding.
- Tenant management.
- User management.
- Subscription management.
- Trial management.
- License management.
- Agent catalogue management.
- Agent lifecycle management.
- Marketplace management.
- Application deployment management.
- Infrastructure monitoring.
- AI provider management.
- Model availability.
- Token usage monitoring.
- Storage management.
- Resource allocation.
- Billing reconciliation.
- Security monitoring.
- Audit monitoring.
- Incident management.
- Support management.
- Backup monitoring.
- Release management.
- Domain management.
- Platform configuration.
- Emergency controls.

### Global operational visibility

Display:

- Total customers.
- Active trials.
- Paid customers.
- Active agents.
- Running workflows.
- Failed executions.
- Application deployments.
- AI usage.
- Infrastructure health.
- CPU and memory usage.
- Storage usage.
- Network health.
- Service availability.
- Operational costs.
- Revenue information where available.
- Security alerts.

Global administrative access must be separate from ordinary customer access.

Support personnel must not automatically receive unrestricted access to customer content. Any authorized support access should be scoped and audited.

---

## 17. AADHI Marketplace

Create a marketplace for reusable agents, applications, workflows and integration capabilities.

The marketplace should support:

- Agent discovery.
- Application discovery.
- Category browsing.
- Search and filtering.
- Agent descriptions.
- Capability information.
- Screenshots or previews.
- Required permissions.
- Compatibility information.
- Pricing.
- Trial availability.
- Installation.
- Configuration.
- Version management.
- Updates.
- Reviews and ratings where appropriate.
- Publisher management.
- Security review.
- Approval before publication.
- License and entitlement validation.

Customers should be able to install validated marketplace offerings into their own tenant environments.

Marketplace content must be isolated and reviewed before execution.

Third-party publisher onboarding, revenue sharing and commercial terms require appropriate business decisions before activation.

---

## 18. Business model

AADHI must support three primary commercial operating models.

### 18.1 Seven-day free trial

Customers should be able to evaluate AADHI and their generated solutions for seven days.

Trial requirements:

- Customer registration.
- Trial activation.
- Customer-specific trial environment.
- Sample or test data.
- Controlled resource allocation.
- AI usage limits.
- Agent execution limits.
- Storage limits.
- Application access.
- Trial expiry.
- Upgrade to a paid subscription.

Trials must not permit uncontrolled production integrations, unlimited resource consumption or unauthorized high-risk operations.

Trial expiry must be enforced server-side.

### 18.2 Paid hosted SaaS

Customers subscribe to use AADHI-hosted solutions.

Support:

- Subscription plans.
- Feature entitlements.
- Agent limits.
- AI usage allowances.
- Application limits.
- Storage allowances.
- Integration entitlements.
- Continuous authorized agent execution.
- Subscription renewal.
- Upgrade and downgrade.
- Cancellation.
- Billing history.
- Invoices.
- Usage-based charging where applicable.

Exact plan names, prices and commercial limits must remain configurable until approved.

### 18.3 Enterprise licensing

Enterprise customers may require deployment within their own infrastructure.

Support:

- Customer-hosted deployment.
- Customer-specific domain.
- Enterprise licensing.
- Private connectivity.
- Enterprise identity integration.
- Dedicated runtime environments.
- Customer-controlled data storage.
- License activation.
- License expiry and renewal.
- Authorized updates.
- Support agreements.
- Enterprise-specific configuration.

Enterprise licensing and deployment must respect the applicable customer agreement.

---

## 19. Payments and billing

Implement a payment-provider-independent billing architecture.

Required capabilities:

- Subscription checkout.
- Payment initiation.
- Payment status.
- Verified payment webhooks.
- Idempotent payment processing.
- Subscription activation.
- Renewal.
- Failed-payment handling.
- Cancellation.
- Refund handling where authorized.
- Invoice generation.
- Billing history.
- Currency support.
- Tax configuration.
- Entitlement management.
- Usage metering.

AADHI is intended for Indian and international customers.

The final payment provider, pricing, currency policy, taxation and commercial terms have not been finalized.

Use test-mode payment integration only until the provider and live activation are explicitly approved.

Do not store raw payment card details.

---

## 20. Domains and product distribution

The following domains are available and form the proposed AADHI product structure.

### aadhi.io

Main public website and product information.

Potential service endpoints:

- studio.aadhi.io — Agent Studio.
- control.aadhi.io — Control Tower.
- app.aadhi.io — Application workspace.
- api.aadhi.io — API gateway.
- connect.aadhi.io — Integration services.
- docs.aadhi.io — Documentation.
- status.aadhi.io — Service status.

### aadhi.online

AI workspace, AI assistant, universal AI services and AI Browser.

### aadhi.shop

Agent and application marketplace.

### Customer trial applications

Use customer-specific subdomains under:

\*.trial.aadhi.io

### Paid customer applications

Use customer-specific subdomains under:

\*.apps.aadhi.io

### Enterprise customer applications

Support customer-owned domains and authorized customer-hosted environments.

### Domain management requirements

- DNS automation.
- TLS certificates.
- HTTPS enforcement.
- Tenant-aware routing.
- Subdomain lifecycle management.
- Custom domain verification.
- Certificate renewal.
- Domain ownership validation.
- Safe domain retirement.

Hostinger manages the existing domains and DNS.

Do not change live DNS records or expose unfinished applications without approval.

The detailed service-subdomain allocation is a proposed architecture and can be refined without changing the overall three-domain product structure.

---

## 21. UI/UX and branding

The AADHI interface must be modern, attractive, responsive, reliable and secure.

It should look like a professional commercial AI platform rather than a basic developer dashboard.

### Design requirements

- Clean visual hierarchy.
- Professional typography.
- Consistent spacing.
- Responsive navigation.
- Modern dashboard components.
- Attractive agent cards.
- Meaningful status indicators.
- Accessible controls.
- Clear forms.
- Useful empty states.
- Loading indicators.
- Clear error messages.
- Smooth but restrained animations.
- Consistent design across all modules.
- Desktop, tablet and mobile support.
- Light mode.
- Dark mode.
- Persistent theme preferences.
- Keyboard accessibility.
- Appropriate contrast.
- Reduced-motion support.

### AADHI branding

Use the original AADHI logo assets previously supplied.

Known logo asset names:

- Aadhi Logo Horizontal White Bg 800x1000-01.png
- Aadhi Logo Vertical White Bg1600x600-01.png

Inspect the actual images before choosing the correct orientation.

The branding uses a blue-purple technology-inspired identity.

Suggested design tokens previously discussed:

- Primary blue: #1976F3
- Secondary blue: #4058F5
- Purple: #6545F5
- Accent purple: #8530F5
- Light background: #F8FAFC
- Dark background: #090E1C

These colours are design guidance, not a requirement to use every colour on every screen.

### Responsive validation

Validate the interface at minimum at:

- 360px.
- 768px.
- 1024px.
- 1440px.

Verify both light and dark themes.

Use actual browser testing and visual inspection.

Do not consider a screen complete merely because it renders without an error.

Every visible button, menu and workflow must perform its intended function or clearly indicate that the feature is unavailable.

---

## 22. Multi-tenant architecture

AADHI must support multiple independent customers on shared infrastructure while maintaining strong isolation.

### Tenant isolation requirements

- Unique tenant identity.
- Tenant-scoped users.
- Tenant-scoped roles.
- Tenant-scoped agents.
- Tenant-scoped applications.
- Tenant-scoped workflows.
- Tenant-scoped knowledge.
- Tenant-scoped integrations.
- Tenant-scoped credentials.
- Tenant-scoped browser sessions.
- Tenant-scoped billing.
- Tenant-scoped storage.
- Tenant-scoped audit history.

All API operations must validate tenant membership and authorization.

Do not rely only on frontend filtering to enforce security.

Cross-tenant access must be prevented at the backend and data-access layers.

Enterprise customers may require stronger physical or deployment isolation.

---

## 23. Authentication and authorization

Support a secure identity and access management framework.

Required capabilities:

- Customer registration.
- Login.
- Logout.
- Secure password storage.
- Email verification.
- Password reset.
- Session expiry.
- Session revocation.
- Rate limiting.
- Brute-force protection.
- Role-based access control.
- Tenant membership.
- User invitation.
- Account lifecycle management.
- Administrative access controls.
- Multi-factor authentication where appropriate.
- Enterprise SSO extensibility.

Suggested roles include:

- Global platform administrator.
- Platform operator.
- Customer owner.
- Customer administrator.
- Customer member.
- Read-only or auditor role where needed.

Permissions must be explicitly defined.

---

## 24. Security architecture

Security must be built into the platform from the beginning.

### Application security

Implement:

- Input validation.
- Output encoding.
- Secure authentication.
- Authorization.
- CSRF protection where applicable.
- XSS prevention.
- SQL injection prevention.
- SSRF prevention.
- Secure session management.
- Security headers.
- Content Security Policy.
- API rate limiting.
- Secure error handling.
- File upload validation.
- Dependency scanning.
- Vulnerability management.

### Infrastructure security

Implement:

- Least-privilege access.
- Dedicated service accounts.
- Restricted deployment runners.
- Non-root containers.
- Network segmentation.
- Private service connectivity.
- Firewall controls.
- TLS.
- Secret management.
- Credential rotation.
- Resource limits.
- Host hardening.
- Security patching.
- Monitoring.
- Backup protection.

### AI security

Implement:

- Prompt-injection safeguards.
- Tool permission enforcement.
- Structured tool inputs.
- Tool output validation.
- Model output validation.
- Sensitive data handling.
- Data exfiltration prevention.
- Approval requirements.
- Cost and usage limits.
- Emergency stop.
- Agent identity and auditability.

### Generated-code security

Generated applications and scripts must execute only in appropriately isolated environments.

Do not give generated code unrestricted access to:

- Host filesystems.
- Platform credentials.
- Docker sockets.
- Other customer workloads.
- Internal platform networks.
- Production databases.
- Administrative APIs.

Static source validation alone is not sufficient to certify arbitrary generated code as safe.

### High-risk operations

Require appropriate authorization and human oversight for sensitive actions, including financial transactions, healthcare decisions, industrial equipment control, drone operations, destructive infrastructure operations and security testing.

Security-testing agents must operate only against explicitly authorized targets and scopes.

---

## 25. Data privacy and governance

AADHI is a confidential project.

Keep source code, architecture, customer data, credentials and internal business information private.

Implement:

- Data classification.
- Tenant-level data ownership.
- Data access controls.
- Encryption in transit.
- Appropriate encryption at rest.
- Secure secret storage.
- Data retention policies.
- Data export.
- Data deletion.
- Audit logging.
- Privacy-aware logging.
- Backup retention.
- Customer consent where applicable.
- Provider data-sharing controls.

Do not send confidential customer information to external AI providers unless authorized by the customer and permitted by the configured data policy.

Support applicable privacy and regulatory requirements for the intended markets.

Do not claim legal or regulatory compliance solely because technical controls have been implemented.

---

## 26. Five-VPS infrastructure

The existing infrastructure consists of five Hostinger VPS servers.

Each server has approximately:

- 8 vCPUs.
- 32 GB nominal RAM.
- 400 GB storage.
- 32 TB nominal bandwidth allocation.

Total nominal infrastructure:

- 40 vCPUs.
- 160 GB RAM.
- 2 TB storage.

The exact operating system versions, usable memory, storage availability and current server configurations must be verified before production deployment.

### VPS 1 — Gateway and frontend

Host address is maintained in the private infrastructure inventory.

Proposed responsibilities:

- Public website.
- Frontend applications.
- Reverse proxy.
- API gateway.
- Authentication entry point.
- TLS termination.
- Customer routing.
- Domain routing.

Existing applications and services are present.

Do not overwrite or remove the existing setup.

The new AADHI implementation must use isolated configurations, ports and deployment resources until migration is explicitly approved.

### VPS 2 — AI inference and model services

Host address is maintained in the private infrastructure inventory.

Proposed responsibilities:

- Ollama.
- Local AI inference.
- AI model management.
- AI gateway services where appropriate.
- Embedding models where resources permit.
- Model availability monitoring.

Existing Ollama model:

qwen3:8b

Existing inference access is restricted. Configure authorized private connectivity when live inference testing is required.

Do not expose Ollama directly to the public internet.

### VPS 3 — Master Orchestrator and Application Factory

Host address is maintained in the private infrastructure inventory.

Proposed responsibilities:

- Master Orchestrator.
- Agent Factory.
- Workflow planning.
- Application Factory.
- Build coordination.
- Integration orchestration.
- Application deployment coordination.

### VPS 4 — Autonomous runtime and AI Browser

Host address is maintained in the private infrastructure inventory.

Proposed responsibilities:

- Agent execution workers.
- Browser runtime.
- Chromium/Playwright.
- Isolated execution environments.
- Browser proxy services.
- Authorized automation tools.
- Resource-controlled application validation.

Untrusted execution must be separated from platform administrative services.

### VPS 5 — Development CI, data and platform operations

Host address is maintained in the private infrastructure inventory.

Current verified role:

- Existing GitHub Actions development and integration runner.
- Rootless Docker.
- Dedicated non-root CI account.
- Regression testing.
- PostgreSQL integration testing.
- Container integration testing.

Proposed future responsibilities:

- PostgreSQL.
- Platform data services.
- Monitoring.
- Backup coordination.
- Platform operational services.

The development runner should be separated from production data and privileged production operations before commercial deployment.

### Infrastructure strategy

Continue current development using VPS 5.

Configure the other servers only when required for actual integration or deployment.

Use:

- Secure private networking.
- Restricted deployment identities.
- Environment separation.
- Firewall policies.
- Service authentication.
- Resource quotas.
- Central monitoring.
- Encrypted communication.
- Offsite backups.
- Documented recovery procedures.

Do not request root passwords or private SSH keys through chat.

Do not perform global Docker pruning, destructive cleanup or modification of unrelated services.

---

## 27. Technical architecture

The following architecture was discussed as the target direction.

It is not necessary to replace the existing implementation merely to adopt every proposed technology.

### Frontend

- Existing workspace frontend as the starting point.
- React/Next.js and TypeScript where appropriate for future development.
- Responsive reusable component system.
- Consistent AADHI design system.

### Backend

- Python.
- FastAPI.
- Modular service architecture.
- Versioned APIs.
- Shared authentication and authorization.
- Agent and application lifecycle services.

### Orchestration

- Existing persistent workflow runtime.
- Shared agent capability registry.
- Durable execution scheduling.
- LangGraph or equivalent where useful.
- Temporal or equivalent durable orchestration where justified.

### AI services

- Existing AI gateway.
- Ollama.
- OpenAI-compatible adapters.
- Provider-specific adapters.
- LiteLLM or equivalent where useful.

### Data

- PostgreSQL as the production database direction.
- SQLite for existing lightweight development and testing where appropriate.
- pgvector or another suitable vector-store implementation.
- Redis where justified for caching or coordination.
- Secure application and document storage.

### Browser and execution

- Chromium.
- Playwright.
- Authenticated browser proxy.
- Isolated browser runtime.
- Containerized workers.
- Stronger sandboxing where arbitrary code execution requires it.

### Infrastructure

- Docker.
- Docker Compose.
- GitHub Actions.
- Reverse proxy such as Traefik or equivalent.
- Private networking such as WireGuard or equivalent.
- Prometheus and Grafana or equivalent monitoring.

### Identity

- Existing identity implementation as the foundation.
- Enterprise identity integration.
- Keycloak or equivalent if justified by the final identity architecture.

### Architecture principle

Prefer a practical, maintainable and scalable architecture.

Avoid unnecessary services, excessive microservices and premature complexity.

Do not migrate to Kubernetes, Temporal, Redis or another major component merely because it was mentioned as an option.

Introduce components when the actual reliability, security, scale or maintainability requirement justifies them.

---

## 28. CI/CD and repository management

Maintain one private AADHI monorepo.

Repository:

aadhim-lab/aadhi-platform

Required engineering practices:

- Version-controlled source code.
- Version-controlled infrastructure configuration.
- Version-controlled requirements.
- Automated regression testing.
- Automated integration testing.
- Browser acceptance testing.
- Security scanning.
- Dependency validation.
- Build validation.
- Deployment validation.
- Release versioning.
- Rollback support.
- Environment-specific configuration.
- Secure secrets.
- Genuine execution evidence.

### Existing CI workflows

- .github/workflows/preview-tests.yml
- .github/workflows/aadhi-integration-tests.yml

### Existing VPS 5 runner

Runner name:

aadhi-vps5-dev

Relevant labels:

- self-hosted
- Linux
- X64
- aadhi-dev
- aadhi-integration

The runner uses a dedicated non-root account and rootless Docker.

Preserve the existing working CI configuration.

Do not bypass failing tests to obtain a successful CI status.

Do not expose production credentials to untrusted CI jobs.

---

## 29. Monitoring, performance and reliability

Implement monitoring across:

- Frontend availability.
- Backend availability.
- Database connectivity.
- Agent execution.
- Workflow queues.
- Browser sessions.
- AI inference.
- API response times.
- Error rates.
- CPU.
- Memory.
- Storage.
- Network.
- Container health.
- Deployment health.
- Backup status.

Provide:

- Health endpoints.
- Readiness endpoints.
- Structured logs.
- Correlation IDs.
- Operational dashboards.
- Alerts.
- Incident history.
- Resource quotas.
- Capacity monitoring.
- Recovery procedures.

### Performance requirements

AADHI should be responsive and efficient.

Use:

- Asynchronous processing where appropriate.
- Durable background workers.
- Pagination.
- Efficient database queries.
- Connection management.
- Resource-aware model selection.
- Bounded concurrency.
- Caching where appropriate.
- Backpressure.
- Per-tenant quotas.
- Controlled browser concurrency.

Do not promise unrealistic latency or throughput without load-test evidence.

Establish measurable performance targets based on actual infrastructure capacity.

---

## 30. Backup and disaster recovery

Implement:

- Automated database backups.
- Application configuration backups.
- Knowledge-base backups.
- Agent configuration backups.
- Required file backups.
- Encrypted backup storage.
- Offsite backups.
- Backup retention.
- Restore procedures.
- Recovery validation.
- Deployment rollback.
- Disaster recovery documentation.

Backups must not exist exclusively on the same server as the primary data.

Perform actual restore tests before production release.

Recovery time and recovery point objectives must be established according to business requirements and infrastructure capability.

---

## 31. Notification and support services

Provide configurable notifications for:

- Agent completion.
- Agent failure.
- Workflow failure.
- Approval requests.
- Application deployment.
- Application health issues.
- Trial expiry.
- Subscription renewal.
- Payment failure.
- Usage limits.
- Security alerts.
- Infrastructure incidents.
- Support requests.

Support in-app notifications and approved external notification channels.

Provide a customer support interface with issue tracking, status updates and authorized diagnostic information.

---

## 32. Development status at handover

The following represents the last known validated implementation history as of 30 November 2026.

Always inspect the latest repository and CI results before relying on these figures.

### Latest known successful commit

67f9cb7bdf0b03a4c106f14f86d3554be0188cab

Commit purpose:

Controlled Chromium HTTPS navigation through the authenticated internal proxy.

GitHub commit:

[https://github.com/aadhim-lab/aadhi-platform/commit/67f9cb7bdf0b03a4c106f14f86d3554be0188cab](https://github.com/aadhim-lab/aadhi-platform/commit/67f9cb7bdf0b03a4c106f14f86d3554be0188cab)

### Latest successful CI workflows

Hosted preview tests:

[https://github.com/aadhim-lab/aadhi-platform/actions/runs/46366373596](https://github.com/aadhim-lab/aadhi-platform/actions/runs/46366373596)

VPS 5 integration tests:

[https://github.com/aadhim-lab/aadhi-platform/actions/runs/46366373477](https://github.com/aadhim-lab/aadhi-platform/actions/runs/46366373477)

Both workflows were confirmed successful.

The previous commit had 90 distinct passing tests verified from actual execution logs. The additional HTTPS navigation test brings the expected suite to 91 tests. Recount the latest actual logs before reporting 91 verified tests.

### Existing implemented foundation

- Private monorepo.
- FastAPI backend.
- Workspace frontend.
- Registration and login.
- Tenant membership.
- Basic role-based authorization.
- Agent catalogue containing all 159 roles.
- Customer job creation.
- AI-generated execution plans.
- Plan review and approval.
- Persistent execution queue.
- Worker execution.
- Checkpointing.
- Retry mechanism.
- Emergency stop.
- Run cancellation.
- Basic scheduling.
- Event-triggered execution.
- PostgreSQL compatibility.
- SQLite-to-PostgreSQL migration.
- AI gateway.
- Ollama adapter.
- OpenAI-compatible adapter.
- Configurable AI model routing.
- AI assistant.
- Tenant daily assistant usage quota.
- Customer Control Tower summary.
- Application blueprint generation.
- Static source artifact generation.
- Artifact integrity verification.
- Static artifact validation.
- Browser session reservations.
- Browser execution reports.
- Offline Chromium runtime.
- Browser session isolation tests.
- Authenticated HTTPS proxy.
- Public destination validation.
- DNS-pinned outbound connection logic.
- Chromium proxy authentication test.
- Controlled HTTPS navigation test.
- Responsive UI.
- Light and dark themes.
- Basic application security headers.
- GitHub-hosted CI.
- VPS 5 integration CI.

### Existing agent execution status

All 159 agent roles are registered.

The existing runtime contains 14 handlers:

- 11 advisory handlers.
- 3 deterministic data-processing handlers.

The deterministic handlers include:

- Agent 55 — Data Engineering: structured record projection.
- Agent 56 — Data Analytics: descriptive statistics.
- Agent 57 — Predictive Analytics: basic linear-trend forecasting.

A limited Agent 55 to Agent 56 result-sharing workflow has been implemented and tested.

These are not 14 complete autonomous business agents.

The remaining 145 roles require meaningful runtime capabilities, and the existing 14 handlers require expansion and domain-specific acceptance testing.

### Existing browser status

The following have been validated in controlled tests:

- Offline Chromium interaction.
- Separate browser contexts.
- Blocked external navigation in the offline runtime.
- Proxy authentication.
- CONNECT request handling.
- HTTPS tunnel handling.
- Controlled local TLS navigation.

Public website navigation is not enabled.

Network-level bypass prevention, interactive remote browsing, AI-driven browser actions and autonomous browser workflows remain pending.

### Existing Application Factory status

The existing Application Factory can generate a blueprint and restricted static source artifacts.

It does not yet provide complete arbitrary full-stack application generation, secure arbitrary-code execution or automatic customer production deployment.

### Existing infrastructure status

VPS 5 CI runner is operational.

VPS 2 has Ollama installed, but live AADHI inference connectivity requires validation.

VPS 1 contains existing services that must be preserved.

VPS 3 and VPS 4 have not received the new AADHI production deployment.

No complete fresh production deployment across the five VPS servers has been validated.

---

## 33. Existing repository files to inspect

### Requirements and architecture

- docs/requirements.md
- docs/deployment.md
- docs/architecture-decision-001.md
- docs/release-acceptance.md
- docs/ai-browser-architecture.md
- agents/catalogue.json

### Workspace frontend

- apps/workspace/index.html
- apps/workspace/style.css
- apps/workspace/app.js
- apps/workspace/account.js

### Core backend

- services/core/main.py
- services/core/security.py
- services/core/storage.py
- services/core/identity.py
- services/core/jobs.py
- services/core/plans.py
- services/core/orchestrator.py
- services/core/agent_factory.py
- services/core/runtime.py
- services/core/worker.py
- services/core/scheduling.py
- services/core/ai_gateway.py
- services/core/assistant.py
- services/core/control_tower.py
- services/core/application_factory.py
- services/core/artifacts.py
- services/core/postgres_storage.py
- services/core/browser_sessions.py
- services/core/browser_egress.py
- services/core/browser_proxy.py
- services/core/browser_proxy_service.py

### Infrastructure

- Dockerfile
- docker-compose.yml
- infra/postgres/compose.yml
- infra/sandbox/compose.yml
- infra/sandbox/validate_static.py
- infra/browser/Dockerfile
- infra/browser/offline_check.py

### Operational scripts

- scripts/preflight.sh
- scripts/migrate_sqlite.py
- scripts/export_artifact.py
- scripts/validate_artifact.py
- scripts/check_browser_session.py
- scripts/check_ai_models.py

### Testing

- tests/
- browser_tests/
- browser_integration_tests/
- integration_tests/
- sandbox_tests/

### CI/CD

- .github/workflows/preview-tests.yml
- .github/workflows/aadhi-integration-tests.yml

Inspect the current repository tree because additional files may have been added after this handover.

---

## 34. Immediate development priorities

### Priority 1 — Preserve the existing validated baseline

- Inspect the latest repository.
- Inspect current CI results.
- Verify actual test counts.
- Identify any new failures.
- Preserve existing functionality.

### Priority 2 — Complete browser network isolation

- Prevent direct network bypass.
- Restrict browser egress to the approved proxy.
- Protect private and platform networks.
- Test redirects, DNS rebinding and restricted destinations.
- Validate actual network isolation using controlled fixtures.
- Ensure cleanup and resource controls.
- Keep public navigation disabled until security gates pass.

### Priority 3 — Functional browser experience

- Real navigation.
- Browser rendering.
- Screenshots or an appropriate interactive remote display.
- Back and forward controls.
- Refresh.
- Tabs and session lifecycle.
- Authorized interaction.
- AI assistant integration.
- Actual execution evidence.

### Priority 4 — Live AI inference

- Validate the existing AI gateway.
- Connect to VPS 2 through an authorized secure mechanism.
- Test actual qwen3:8b inference.
- Measure latency and resource consumption.
- Validate model selection.
- Implement provider error handling and approved fallback.
- Validate usage quotas.

Request VPS 2 access when the integration is ready.

### Priority 5 — Autonomous agent execution

- Expand actual tool-based capabilities.
- Improve workflow dependency handling.
- Improve persistent state and recovery.
- Implement agent configuration.
- Implement secure tool registration.
- Implement approval controls.
- Implement scheduled and event-driven business workflows.
- Add role-specific acceptance tests.

### Priority 6 — Complete Application Factory

- Expand beyond static source artifacts.
- Generate functional backend and frontend applications.
- Generate database schemas and migrations.
- Validate dependencies.
- Execute builds in isolated environments.
- Run actual functional tests.
- Deploy validated trial applications.
- Support application versioning and rollback.

### Priority 7 — Universal Integration Hub

- Reusable connector framework.
- Secure credentials.
- REST, SOAP, OData and MCP support.
- Webhooks.
- File integration.
- Private customer gateway.
- Initial end-to-end business integrations.

### Priority 8 — Complete UI/UX

- Apply original AADHI branding.
- Improve navigation.
- Complete Agent Studio.
- Complete AI Browser interface.
- Complete application management.
- Complete Customer Control Tower.
- Implement schedule management UI.
- Implement artifact and deployment management UI.
- Validate responsive design and accessibility.

### Priority 9 — Commercial functionality

- Seven-day trial lifecycle.
- Subscription entitlements.
- Marketplace.
- Billing test mode.
- Enterprise licensing.
- Customer onboarding.
- Usage metering.

### Priority 10 — Global administration and infrastructure

- Global Control Tower.
- Infrastructure monitoring.
- Deployment automation.
- Backup and recovery.
- Security hardening.
- Distributed deployment.
- Production acceptance.

Development can proceed across independent workstreams when appropriate. Do not allow one incomplete module to unnecessarily block unrelated implementation.

---

## 35. When to configure the remaining VPS servers

Do not require all servers to be configured before continuing repository development.

### VPS 2

Request access when actual AI inference connectivity and performance validation are ready.

### VPS 4

Request access when browser and autonomous runtime isolation are ready for dedicated integration testing.

### VPS 3

Request access when the orchestration and Application Factory components are ready for distributed execution.

### VPS 1

Request access when the integrated frontend and backend are ready for a private preview and controlled gateway deployment.

### VPS 5

Continue using the existing CI runner.

Before production, separate development CI execution from sensitive production data and administrative services.

### Deployment rules

- Use restricted service identities.
- Use dedicated deployment workflows.
- Preserve unrelated existing applications.
- Do not expose incomplete services publicly.
- Do not modify live DNS without approval.
- Do not activate live billing without approval.
- Do not perform destructive operations without explicit authorization.

I will provide additional server access whenever it is genuinely required.

---

## 36. Testing and acceptance requirements

Every implemented feature must have appropriate automated tests.

### Required test categories

- Unit testing.
- API testing.
- Database testing.
- Integration testing.
- Functional testing.
- Browser testing.
- UI acceptance testing.
- Regression testing.
- Security testing.
- Tenant isolation testing.
- Failure recovery testing.
- Performance testing.
- Load testing.
- Deployment testing.
- Backup and restore testing.

### Important acceptance scenarios

#### Scenario 1 — Autonomous scheduled agent

A customer creates an agent, configures a recurring schedule, closes their browser and later verifies that the agent executed independently with persistent results and audit history.

#### Scenario 2 — Multi-agent workflow

One agent produces a result, another agent consumes it, the workflow handles failures correctly and the final result is persisted.

#### Scenario 3 — Existing ERP integration

An authorized customer connects an existing ERP, creates a workflow, performs an approved operation through supported business APIs and receives verified execution evidence.

#### Scenario 4 — Generated business application

A customer describes a business application. AADHI generates, builds, tests and deploys a functional application with persistent data, authentication and appropriate business workflows.

#### Scenario 5 — AI Browser

A customer opens an authorized website through the isolated browser, interacts with the page and uses AI assistance to execute an approved browser task.

#### Scenario 6 — Trial lifecycle

A customer activates a seven-day trial, accesses the solution, reaches the configured limits or expiry and receives the correct entitlement restrictions.

#### Scenario 7 — Subscription lifecycle

A test-mode payment is verified, the subscription is activated and the correct customer entitlements are applied.

#### Scenario 8 — Tenant isolation

One customer cannot access another customer's agents, applications, data, browser sessions, credentials, files or execution history.

#### Scenario 9 — Failure recovery

A worker or service is interrupted. The system recovers safely without losing validated state or duplicating sensitive external operations.

#### Scenario 10 — Backup recovery

A validated backup is restored into an authorized environment and the restored data and application functionality are verified.

#### Scenario 11 — Deployment rollback

A failed release is detected and the previous validated version is restored without unauthorized data loss.

#### Scenario 12 — Responsive UI

The complete customer-facing interface works at desktop, tablet and mobile sizes in light and dark modes.

---

## 37. Definition of done

A feature is complete only when:

- Actual source code exists.
- The functionality is implemented.
- Appropriate tests exist.
- Tests have been executed.
- Results have been verified.
- Security and authorization are implemented.
- Error handling is implemented.
- Required UI controls work.
- Required documentation is updated.
- Changes are committed to GitHub.
- Existing validated functionality remains operational.
- Relevant integration or deployment validation has passed.

Do not mark a feature complete based only on:

- A design.
- A roadmap.
- A placeholder.
- A static screen.
- A generic AI prompt.
- A mocked response.
- A registered agent name.
- An unexecuted test.
- An unverified deployment.

Distinguish between component-tested, integration-tested, acceptance-tested and production-ready functionality.

---

## 38. Development reporting format

Whenever I request AADHI status or continuation, report actual implementation evidence.

Include:

### Completed in the current development session

- Features implemented.
- Files created or modified.
- Defects fixed.
- Architecture changes.
- Security improvements.

### GitHub evidence

- Commit IDs.
- Commit descriptions.
- Relevant pull requests where applicable.

### Test evidence

- Actual executed tests.
- Passed tests.
- Failed tests.
- Skipped tests.
- CI run IDs.
- Relevant execution logs.
- Known test limitations.

### Requirement status

- Implemented.
- Partially implemented.
- Pending.
- Blocked.

### Infrastructure status

- VPS 1.
- VPS 2.
- VPS 3.
- VPS 4.
- VPS 5.

### Blockers

Clearly identify:

- Missing access.
- Missing credentials.
- Technical failures.
- Business decisions.
- Security restrictions.
- Infrastructure limitations.

### Next implementation activity

Identify the next practical development deliverable.

### Action required from me

Request only the exact action that is genuinely necessary.

Do not invent progress, test results, commit IDs, server access, deployments or background execution.

---

## 39. Decisions requiring my approval

Request my approval before:

- Live payment activation.
- Final subscription pricing.
- Commercial licensing terms.
- Third-party marketplace revenue sharing.
- Paid external AI service consumption beyond approved budgets.
- Live DNS changes.
- Production deployment.
- Production data migration.
- Destructive infrastructure operations.
- Access to customer production systems.
- High-risk autonomous operations.
- Major architectural changes that materially affect cost, security or maintainability.

Routine engineering decisions, implementation, debugging, testing and safe repository development should proceed without repeatedly asking for approval.

---

## 40. Documentation requirements

Maintain the following consolidated documentation in the private repository:

- AADHI_MASTER_REQUIREMENTS.md
- AADHI_DEVELOPMENT_STATUS.md
- Architecture documentation.
- Agent capability matrix.
- API documentation.
- Integration documentation.
- Security documentation.
- Deployment documentation.
- Infrastructure inventory.
- Operational runbooks.
- Backup and recovery procedures.
- Release acceptance checklist.
- Customer documentation.
- Administrator documentation.

Keep documentation aligned with actual implementation.

The master requirements must remain the authoritative product scope, while the development status must reflect verified progress.

---

## 41. Final expected outcome

AADHI must ultimately be a complete AI-powered platform where customers can describe a requirement and receive a functional, validated and deployed solution.

The platform must support the full lifecycle:

Requirement → Analysis → Agent Creation → Application Creation → Integration → Testing → Deployment → Autonomous Execution → Monitoring → Maintenance.

The solution must include:

- Master Orchestrator.
- All 159 mandatory agent roles.
- Custom agent creation.
- Autonomous 24/7 execution.
- Agent Studio.
- Application Factory.
- Universal Integration Hub.
- Universal AI services.
- AI Browser.
- Knowledge and memory.
- Customer Control Tower.
- Global Control Tower.
- Marketplace.
- Seven-day trials.
- Paid subscriptions.
- Enterprise licensing.
- Secure multi-tenant architecture.
- Attractive responsive UI.
- Automated CI/CD.
- Distributed five-VPS deployment.
- Monitoring.
- Backup and recovery.
- Operational support.

Do not reduce the project scope to a chatbot, static dashboard, agent catalogue or demonstration platform.

Continue actual development from the existing repository until the approved functional, security, operational and commercial acceptance requirements are satisfied.

The final platform must be reliable, secure, maintainable, scalable and suitable for real customers.

Start by inspecting the latest GitHub source code and CI execution results, then implement the next pending requirement.

Do not restart development from scratch.

## 42. Original AI Platform Browser Plan — Mandatory Scope Clarification

AADHI is an integrated AI-native browser, universal AI platform, autonomous agent platform and application development ecosystem.

### 42.1 Native AI Browser

Support both a web-accessible AI workspace with secure remote browser execution and a native Chromium-based desktop browser. Native delivery is mandatory and can be phased. The desktop browser includes integrated AI, agent automation, session management, navigation, tabs, downloads, history and privacy controls. Windows is the proposed first release, followed by macOS and Linux according to the approved roadmap.

### 42.2 Universal AI Hub

Provide one interface for supported AI providers. Support customer-provided credentials (Bring Your Own Key), AADHI services through subscriptions and usage allowances, and private or customer-hosted models. Let customers select permitted models according to requirements, subscriptions and budgets while retaining provider-specific capabilities.

### 42.3 Desktop and computer automation

Support desktop application interaction, mouse and keyboard operations, authorized screen understanding, file and document operations, desktop workflows, existing application integration, repetitive business processes, approved local scripts, and remote or customer-hosted execution. Use a separately authorized local or remote runtime with scoped access to computers, credentials, private files and administrative functions. Require appropriate authorization for sensitive and destructive operations.

### 42.4 Unified automation architecture

Use shared orchestration, permissions, monitoring and execution where practical for browser and desktop tools, APIs, database connectors, MCP, files, schedules, events, conditions, multi-agent workflows and customer-hosted gateways.

### 42.5 Independent agent execution

Server-hosted agents must continue authorized operations when the browser closes, the user logs out, or the customer's computer shuts down. Show which local operations require an active device and handle disconnections safely.

### 42.6 Single integrated product ecosystem

Integrate the AI Browser, Universal AI Hub, AI Assistant, Master Orchestrator, Agent Studio, Agent Factory, Application Factory, Automation Engine, Integration Hub, Knowledge and Memory Services, Marketplace, Customer and Global Control Towers, and Subscription and Licensing Services. Normal hosted use must work without customers installing or configuring the individual backend components.

### 42.7 Extensibility

Support registration of new capabilities, connectors and models, along with custom agents. The platform must accommodate future requirements beyond the initial 159 roles, providers, integrations and application templates without a platform redesign.

### 42.8 Scope preservation

Deliver the native browser, desktop automation, multi-provider selection and independent execution incrementally within the existing repository and with appropriate security controls. Keep requirements from both the original browser plan and the master handoff in the traceability matrix. Explicitly track open requirements.
