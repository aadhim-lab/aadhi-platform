# Enterprise workspace implementation

The AADHI workspace uses React for navigation and Agent Studio, with existing
workspace controllers backed by FastAPI. The database is tenant-scoped, with
SQLite preview storage and PostgreSQL migration and restore exercised in CI.
Keep the current staged deployment and reuse the existing plan and worker APIs.

| Workstream | Audit result | Implementation and acceptance |
|---|---|---|
| Plan review | Plans were rendered inline without export. | Make steps inspectable, collapsible and downloadable. Verify the real draft, review and execution journey in Chromium. Dedicated plan routes, editing and execution timelines remain open. |
| Application Factory | Tenant-scoped bundles are integrity-checked and inspected as text. | Download the saved source bytes from the inspector. Keep static validation evidence visible. A folder tree, syntax highlighting and build/deployment lifecycle remain open. |
| Executive dashboard | Aggregate run counts, schedules and usage already exist. | Calculate success rate from succeeded and failed runs, with an explicit empty state. Integration health, time saved and ROI require instrumentation and measured baselines. |
| Agent management | Catalogue includes 159 entries. Only registered capabilities execute. | Document inputs and outputs and add independent tests per capability before presenting it as available. Reusable agents and the full lifecycle remain open. |
| ERP/CRM playground | CRM stage counts and ERP order-status counts execute on supplied JSON records. | Add upload and field mapping, result comparison and export. For connected tests, start with a specific authorized sandbox and read-only connector. |
| External integrations | Provider credentials, discovery and production activation are pending. | Add tenant-scoped credential storage, connector permissions, audit, revocation and explicit approval for writes before production acceptance. |

The visual references inform panel hierarchy, compact tables and clearer
operations views. Retain AADHI branding and separate workspace navigation.
Verify changes through hosted Chromium, VPS 5 integration, and the gated
VPS 1 staging rollout. Connected ERP/CRM acceptance requires an authorized
sandbox, a scoped workflow and expected results.
