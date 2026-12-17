# Client demo script (about 25 minutes)

Before the call: open `https://aadhi.online` in a fresh browser window, sign in
once with the demo owner account, and keep a second tab on `https://aadhi.shop`.

## 1. The platform story (3 min), `aadhi.online`
1. Hero: "One Aadhi. Everything connected." Point out the three promises under
   the buttons: approval before every action, your choice of models, isolated data.
2. Scroll to **Agents that do the work**: the two flagship agents are live.
3. **Models, security and governance**: local, cloud or your own key; approval
   gates; full audit trail.

## 2. Marketplace (3 min), `aadhi.shop`
1. Filter **ERP**, open **ERP Operations Agent** details.
2. Click **Install**. You land in the workspace with an install prompt;
   click **Install now**. The package shows as installed for the organization.
3. Open a preview package (e.g. Healthcare) to show the early-access form.

## 3. ERP Operations Agent (8 min), `/erp`
1. **Choose the data**: *Load sample company* (Shakti Precision Components).
   Mention CSV import with templates for any ERP.
2. **Ask**: pick "Which invoices should we hold before this week's payment run?"
3. **Review and approve the plan**: six checks, the data fingerprint, read-only.
   Click **Approve and run**.
4. **Results**: the summary, KPI tiles, then:
   - *Invoice match*: SLP-0950 duplicate, CBC-7781 billed more than received,
     NC-3320 and KL-2290 price variances.
   - *Replenishment*: tick items, **Approve requisitions**.
   - *Vendors*: on-time scorecard.
5. Download the full report.

## 4. App Builder & Deploy Agent (7 min), `/builder`
1. Pick the **Inventory & stock** template (or type the client's own idea).
2. **Prepare build plan**, then **Approve and build**. Watch the stages.
3. **Preview** at desktop, tablet and mobile widths.
4. Ask for a change ("add a low-stock filter and a CSV export"). Version 2 appears.
5. **Publish** with a short name. Open the live link. Show **Take offline**.

## 5. Governance (4 min)
1. **Agent Tower** (`/agent-tower`): every agent, what is waiting for approval,
   runs and success rate, the last task each agent ran.
2. **Control Tower** and **Execution Monitoring**: the same runs organization-wide,
   with stop and resume.
3. **Integrations & MCP**: connect the sandbox ERP and show MCP access for AI clients.

## If something goes wrong
- A model is slow: ERP results never depend on the model (the summary falls back
  to rules). For the App Builder, show a previously published app.
- Signed out after a browser restart: sign in again; the session lasts for the tab.
