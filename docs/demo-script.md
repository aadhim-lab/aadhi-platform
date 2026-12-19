# Client demo script (about 30 minutes)

Before the call: open `https://aadhi.io` in a fresh browser window, sign in once at
`https://aadhi.online/workspace` with the demo owner account, and keep a tab on `https://aadhi.shop`.
Have the address, user and password of a test ERP ready (for example the bdtask Sales ERP demo).

## 1. The platform story (3 min), `aadhi.io`
1. Hero, then **Platform**: agents in your own systems, App Builder, Control Tower, Marketplace.
2. **Download**: the Aadhi AI Browser for Windows (installer and portable) and Android; iPhone on request.
3. **Pricing**: start free on the Aadhi model, premium models (Claude, GPT) with Pro.

## 2. Dashboard (2 min), `aadhi.online/app`
The get-started checklist, approvals waiting, running/completed/failed, connected systems,
recent activity and *Your agents*. Point out the bell (notifications) and the four menu groups.

## 3. ERP Agent in the customer's own ERP (8 min), `/erp` → *Work in your own ERP*
1. **Connect your ERP**: name, address, sign-in user, password → *Connect and find forms*.
   Aadhi signs in and lists the forms it found (customers, suppliers, products, quotations...).
   No API or plugin is needed; API systems connect from Integrations.
2. Pick **Add Customer** (enable it once; writes are off by default).
3. Describe the work: "Create 5 new customers from this week's trade-show contacts in Chennai".
   *Prepare records*: a table of records matching the ERP's real fields. Edit one cell.
4. *Approve and post*. The run posts each record, shows a result per row and sends a notification.
   The same approval is also available in **Control Tower**.
   (On the bdtask demo every record is refused with "This is a demo project. Data modification is not
   allowed." That is the ERP's own answer, shown honestly per record. On a real ERP the records are created.)
5. Mention the same flow works for CRM, Sales, HR and Procurement agents (`/actions`).
6. Optional: *Review ERP data* tab, load the sample company and run the read-only review.

## 4. Execution Monitoring and Control Tower (4 min)
1. **Execution Monitoring** (`/runs`): every run from every agent. Open the ERP run: the visual timeline
   (prepare, approval, one step per record), switch to **JSON log**. Filters by status and kind.
2. **Control Tower**: *Approvals from every agent* at the top, then organization-wide runs and schedules.
3. **Agent Tower**: "ERP Agent · in your systems" next to the other agents.

## 5. App Builder & deploy (8 min), `/builder`
1. Pick **Sales CRM** (or open *Application Factory → Templates → CRM Application*, which opens the builder).
2. *Prepare build plan* → *Approve and build*. The result is a complete app: dashboard with KPIs and charts,
   tables with search/sort/filter, kanban board, calendar, forms, CSV import/export, dark mode, phone layout.
3. Ask for a change ("add a priority field to deals"). Version 2 keeps all sample data.
4. **Publish**: the app goes live at `https://<name>.aadhi.online/` for testing and sharing. Own domain: contact us.

## 6. Tasks & schedules and AI plan (3 min)
1. `/tasks`: pick the Data Analytics Agent (a sample input is filled in), *Prepare plan* → *Approve and run now*;
   or *Approve and schedule* daily.
2. `/ai-hub`: the organization is on Aadhi Free (Aadhi-hosted model, usage today). *Upgrade to Pro* sends a request.

## If something goes wrong
- The local model is slow (CPU): records fall back to the rules engine automatically; for App Builder show a
  previously published app while the build runs (builds run in the background, 3 to 7 minutes on the free model).
- Signed out after a browser restart: sign in again.
