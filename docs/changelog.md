# Changelog: live branch

Changes merged into `claude/monday-demo-erp-appfactory`, the branch deployed on
vps1. Newest first. Each entry links its pull request.

## 2 January 2027

**Nothing runs after a trial or plan has ended**
- The workspace became read-only, but work that was already set up went on: schedules, queued tasks, built agents, repeating goals, app builds and approved batches, and apps connected through an access token. All of it is now paused from the second the trial or plan ends, and no AI model is called. It goes on with a plan; missed times are not made up. See [accounts and billing](accounts-and-billing.md).

## 31 December 2026

**Research is checked against its sources**
- A person asked whether the results are accurate. A check by hand found wrong facts in good-looking answers: a tax label, a price that "could not be found" but was on the page, and a free plan that has more than was said. Aadhi now opens the source pages again before it shows an answer, corrects such mistakes, and lists what no page confirms. See [ready-made helpers](ready-helpers.md).
- A page that does not mention something no longer "corrects" an answer. The check had changed two right statements, because it saw only parts of long pages. It now sees more of each page, and where lines are left out.
- When an expert's text rests on a wrong fact, the expert writes it again with the right one, because the advice may change too.
- Helpers are told to give the web address of the page for every price and key fact. An answer without any says that nothing could be compared.
- A long comparison was cut off when the helper had no room left, and was still called finished. The helper now has to answer earlier, and the coordinator sees when an answer is not complete.
- Research after a quick look at a website by the n8n workflow no longer asks for approval.
- A tool call that a model wrote as text is no longer taken as the answer of a helper. The next model answers instead.

## 29 December 2026

**Request for quote replaces prices**
- The website, Plan & billing, emails and terms show no amounts. Each paid plan has a **Request for quote** button, and the request is emailed to `AADHI_BILLING_CONTACT`. See [accounts and billing](accounts-and-billing.md).
- Every page was checked for alignment on desktop, tablet and phone: page titles start at the same edge, buttons in a row of cards share one line, and status labels sit at the right of their heading.
- The `AADHI_PRICE_*` settings are no longer used. New Razorpay and UPI orders cannot be created; open ones can still be paid.
- The list of demo and quote requests is for Aadhi operators only. Before, the owner of any organization could read it.

## 28 December 2026

**A goal that waits for you no longer uses AI**
- When a step had failed in a connected system or a built agent and the goal asked the person what to do, the same check was made again every one or two minutes, with a new AI call and a new notification each time, until the person answered. It is now made once. If the work succeeds later, the goal still goes on by itself.
- Research by Hermes and OpenClaw no longer counts against the 100 AI requests that an organization has per day. One task takes dozens, so the third task of a day said that the AI limit was used up while money was left. The limits in dollars still apply, and a task ends after 25 steps or 40 lookups.
- Checking the work of a goal is no longer mistaken for programming, which sent it to the slowest models.

## 28 December 2026

**Video Maker thinks first**
- People said that it only repeated what they typed. It did so when the AI did not answer in time: it then cut the typed text into scenes. It no longer does that by itself.
- It now works out what the person wants and finds three story ideas before it writes, shows this on the page, and lets the person choose another idea. Lines that only repeat the typed text are sent back.
- Storyboards are no longer treated as programming work, which sent them to the slowest private model.

## 28 December 2026

**Research by agents costs much less**
- Hermes and OpenClaw always use the low-cost models. A task with a long description or a word such as "compare" ran on the most expensive ones before, and a few web searches could use up an organization's daily limit.
- Input that DeepSeek still has from the step before is counted at DeepSeek's price for it, and not at the full price (`ai_budget.py`).
- A helper answers after 25 steps at the latest. When the day's AI limit is used up, a goal says so and goes on by itself the next day.

## 26 December 2026

**Social Media Agent** (`/social`)
- Say what to post, and Aadhi writes it for Facebook, Instagram and YouTube, with a picture or a video. Check it, change it, approve it, and it goes out at once or at the chosen time. Nothing is posted without an approval. It can use a list from a connected system, and take part in Orchestration.
- Connecting accounts needs an app at Meta and one at Google. Until then, people can copy the text and save the picture. See [Social Media Agent](social-media-agent.md).
- In square pictures and videos of a shop, the headline is below the awning.
- nginx accepts uploads up to 45 MB (was 25 MB), for videos.

**Sign up and sign in without getting stuck**
- A new workspace starts at once. The confirmation email is sent in the background and must be answered within 72 hours, so a mail problem no longer locks anyone out. Inviting people, publishing and mail in the organization's name still need a confirmed address. See [accounts and billing](accounts-and-billing.md).
- **Sign in** and **Sign up free** are in the header, one form shows at a time, and `/login`, `/signin`, `/signup` and `/register` work. The company name is optional.
- Operators see a red warning when the mail server refuses Aadhi's mail, and missed confirmation links are sent once it works again.

**Faster pages**
- Pages, scripts and styles are compressed, and the browser keeps them until they change (`web_assets.py`). The font is 64 KB instead of 352 KB.

**Agents finish what you ask for**
- A goal starts with the work and not with questions. Aadhi assumes what is usual, says so in the result, and asks only for records it cannot see, with a button to connect the system or a place to paste them.
- Looking something up on the internet no longer waits for approval. Anything that changes or sends something still does.
- A goal can build an app or a video in one step and finishes with the thing itself: **Copy**, **Save**, or a button that opens it.
- Research that only mentions contacting or WhatsApp ("how to contact them") no longer waits for approval, and a message or template is written at once with places to fill in.
- The AI models page and the home page say where requests go on every plan: DeepSeek, OpenAI or Claude, with Aadhi's own model as the backup. They said before that free workspaces never use an outside provider.
- The privacy policy (version 2026-12-28) says the same, and that the free trial starts when the account is created.
- "Every morning" sets the repeat, and "mail it to me" sends the result to your own confirmed address.
- The dashboard shows **What you asked for** with the progress of each goal.

## 25 December 2026

**Video Maker** (`/videos`)
- Describe an idea in your own words, in any language, and Aadhi turns it into an animated video with music, 15, 30 or 60 seconds long and wide, tall or square. Watch it, ask for changes in words, edit the text, and download it in full HD. See [Video Maker](video-maker.md).

**A guide in every page**
- **Guide** in the header explains the page that is open: what it is for, the steps, an example and a tip. **Guide** in the menu (`/guide`) has the first steps, what is new, "I want to…", every page and the common questions, with a search (`guide.jsx`).
- When a page changes, change its entry in `guide.jsx`. `tests/test_guide.py` checks that every page in the menu has one.

**Hermes, OpenClaw and n8n join a goal by themselves**
- They are in the team of **Orchestration** without being turned on first. The first step that needs one turns it on: n8n workflows at once, Hermes and OpenClaw after an owner's or admin's approval. See [ready-made helpers](ready-helpers.md).
- Hermes opens web pages itself. It could only search before (`hermes_pages.py`).

**Easier to use**
- "Add 20 books" without details used to end as failed. Aadhi now asks for them: type them in, use Excel or Google Drive, or let it make up examples, which always wait for approval.
- **Ask Aadhi** is in the header and no longer covers buttons. The trial notice takes one line on phones. Records to check are shown as cards on phones.
- A second tab, or a reload, no longer shows the sign-in page while the session opens. When Aadhi cannot be reached, for example during an update, it tries again. Before, that signed people out.
- In the sample company, an item that it does not have is asked for. Before, Aadhi filled in other items.
- Menu titles, "Stop all agents" and other small texts can be read in the light theme.

## 24 December 2026

**Hermes, OpenClaw and n8n, ready to turn on**
- **Integrations** and the team list in **Orchestration** offer a private Hermes, a private OpenClaw and three ready-made n8n workflows (news feed, website check, exchange rates), run by Aadhi. Turning one on needs no installation and no details. Connecting your own works as before.
- They appear only when the server has them. See [ready-made helpers](ready-helpers.md) for the setup and the safeguards.
- Work titles are short: the results that Orchestration hands to a step no longer show up in them.
- The dialog for connecting the sample company showed "nullnullnullnull", and its Cancel button could not be read in the dark theme. Both are fixed.

**Demo agents on real data**
- New page **Try a demo agent** (`/demo-agents`): seven of Aadhi's own agents, each reading a real public source with its original address (`agent_samples.py`, `demo-agents.jsx`). Trying one saves nothing and needs no AI model.
- **Make my own** opens Agent Builder with the request, the choices and the source filled in. The deployed agent runs on its schedule like any other.
- Sources: Mozilla Bugzilla, European Central Bank rates (Frankfurter), World Bank, openFDA, U.S. Geological Survey, and public websites. All are free and need no key. See [the list](agents-and-app-builder.md#demo-agents-servicescoreagent_samplespy).
- Agent runs link each item, and the whole result, to the original source when there is one.

**Forms of applications without an API** (`webapp_connector.py`)

- Forms are sent the way a browser sends them: with the pressed button, file boxes, radio choices, repeated fields and the form's own page as the referring page. Applications that save only when they receive their button used to show the form again and save nothing.
- Fields marked with a star or as required, and dates, are checked before anything is sent. "2023" in a date box is said, not sent.
- When an application refuses a record, its reason is shown, also when it comes as a pop-up, as JSON errors or as a database error. Otherwise the empty fields it marks as needed are named.
- Lists shown in pages are read past the first page, including the last pages, so new records are found.
- The form is read again just before it is filled, so a connection never works with old fields.
- A form that a script on the page sends is sent to that script's address, with the header the script would add. Relative addresses follow the page they are on.
- Sample records fill every field and pick a choice for every list. A picture box can be filled with a plain placeholder picture.
- When the application gives no clear reason, the new text on its page and the fields and files left empty are shown.
- Choice boxes that a script draws (a hidden field with its choices in the page, as in Alpine or Livewire) are read as lists with their names. This was why "Add Book" failed in a real library application: Author, Category and Rack were not seen.
- Connecting works from an application's public home page: the sign-in page is found by its link. Links that change the application's language are never opened.
- A redirect to the list after saving counts as saved, also when that list has a search form. "The category field is required" counts as a clear refusal.
- When a request leaves out details, the record is prepared anyway, and the missing ones are asked for on the check screen. Refused records can be corrected and tried again there.

**One simple flow and a shorter menu**
- **Give an agent work** is one path: connect your system, say what you need, check it, see the result. One box comes first, one button allows a form and prepares the records, and only the current step is on screen. The agent, the fields and other details wait under "More options".
- The menu shows what people use every day (Home, Work, Build, Set up). The rest is under **More**.
- **Home** starts with "What do you want to get done?" and three first steps. Page headings, Agent library, Agent Builder, Activity and Connect your systems lost counters, tabs and buttons that few people need.

**Orchestration as a picture**
- The plan is drawn as stages. Add an agent with + or drag it from the team, move steps, and select a step to change it. What needs a person is on top. A plan can be drawn before anything starts.

**Orchestration**
- New page **Orchestration** in the menu: what every agent does now, what needs you, what comes next and what was done in the last 24 hours, across goals, tasks, connected systems and built agents.
- Give a goal in plain words, once or repeating. A coordinator plans the steps, gives each to the agent that fits (a connected application, a built agent, an Aadhi expert or an outside helper), checks the results and changes the plan when a step fails, up to 3 times before it asks (`orchestration.py`).
- People can reword, reorder, reassign, add or remove steps, pause, skip, repeat, or tell the coordinator what to change. Records, emails and outside helpers still wait for approval, and an email address nobody wrote is asked for.
- One request is one record: a quantity ("40 units") is no longer read as a number of records, an agent's identical records are saved once, and a step of a goal never fills gaps with examples, not even in the sample company. "For example" or "our sample company" no longer counts as asking for made-up records.
- Work that is always allowed still asks when an agent worked out more than 10 records itself.
- A question from the coordinator names the item and figures found by the steps before it.
- Deployment backups on the server are readable by root only.
- New connections under **Agents & automation**: n8n workflows (webhook or MCP), Hermes Agent and OpenClaw. A task that may have been done is never sent twice without asking.

**Agent work you can trust, in any connected application**
- A record counts as saved only when the application says so, or when it is found in the application's own list afterwards. A form shown again without a message used to count as "succeeded".
- One shared sign-in per connection instead of one per record. When an application answers "too many requests" (HTTP 429), the work waits and continues by itself (`webapp_connector.py`, `agent_actions.run_due`).
- Agents no longer make up records for your own systems. Say "sample" to get examples; those are marked and always ask first.
- **Add from a list**: Excel, CSV, a Google Sheets link or a Google Drive file, up to 1,000 rows, with column matching and row-by-row problems (`bulk_import.py`). An agent can also read the list on every run and add only the new rows.
- **From now on**: an owner or admin can allow one kind of work in one application for good, up to 200 records at a time. Payments, deletions, emails and made-up examples always ask. The list, with a button to end each one, is in Approvals.
- Work is prepared and saved in the background, survives a restart without saving a record twice, and the rest can be tried again.
- Payouts are followed until the bank finishes them, a bill that was already approved is held instead of offered again, and approvals waiting more than a day are reminded once a day (`followups.py`).
- Reminders to people in an overdue list: one email per person with exactly their records, after approval, not repeated within 3 days.
- **Ready-made use cases** by type of business in Agent Builder (`use_cases.py`, `GET /api/agent-use-cases`).

## 23 December 2026

**Agents that work in your own application**
- Agent Builder has a dropdown of the organization's connected applications: web apps with no API, API connections and MCP servers (`app_agent.py`).
- A run reports job by job what was read, what was found (overdue and still-active records are worked out from the records) and what needs a person. An interrupted run is flagged, and each result can be emailed.
- A request that names your application ("Application: Library. Each run: list overdue books") designs an agent for that application instead of a ready-made finance agent, and the application is preselected by its full name.
- **My agents** under Build: run, pause, open or remove the agents the organization built.

**Ease of use, in every area**
- Navigation regrouped with plain names (Give an agent work, Approvals, Activity, My apps, Connect your systems).
- New users can try agents on a sample company in one click. Lists from the sample company, and from any API that names its list after the contents, are now read (they came back empty). Number fields are sent as numbers.
- Workspace settings opens again (it was blank). Agent Builder runs show the right date.
- Errors appear next to the button that caused them, in plain words. "Stop all agents" asks first.

## 20 December 2026

**AI layer (Aadhi Universe)**
- [#72](https://github.com/aadhim-lab/aadhi-platform/pull/72): Long agent streams stay alive (SSE keep-alive comments, 900 s minimum for agent calls on the local model). There's a **local model pool**: `AADHI_AI_EXTRA_BASE_URLS` spreads local requests across several Ollama servers with failover. vps3 is the second server.
- [#66](https://github.com/aadhim-lab/aadhi-platform/pull/66): No more 98 s first answer. Every local request uses one context size (`AADHI_OLLAMA_NUM_CTX`), tool calls are native, and the worker reloads the model every `AADHI_OLLAMA_WARM_SECONDS`.
- [#60](https://github.com/aadhim-lab/aadhi-platform/pull/60): Tool calling on the OpenAI-compatible API, for Hermes Agent, n8n, Goose and OpenCode.
- [#57](https://github.com/aadhim-lab/aadhi-platform/pull/57): **Aadhi Universe**, one routed model over Claude, OpenAI, DeepSeek, Ollama Cloud and the Aadhi-hosted model. Adds local per-tier models and the OpenAI-compatible API at `/api/openai/v1`.

**Agents**
- [#73](https://github.com/aadhim-lab/aadhi-platform/pull/73) (open): The rates email names currencies worked out from a dollar peg.
- [#71](https://github.com/aadhim-lab/aadhi-platform/pull/71): AED and SAR from their US dollar pegs. Missing currencies are named.
- [#70](https://github.com/aadhim-lab/aadhi-platform/pull/70): Exchange rates follow Frankfurter's move to `api.frankfurter.dev`. Weather picks the real city.
- [#69](https://github.com/aadhim-lab/aadhi-platform/pull/69): One live-data layer (`live_sources.py`). Adds "email me", alert-only sends, and custom agents that return results, not plans.
- [#65](https://github.com/aadhim-lab/aadhi-platform/pull/65): The fetch-and-email message is built at once from the records, with a clear subject.
- [#64](https://github.com/aadhim-lab/aadhi-platform/pull/64), [#63](https://github.com/aadhim-lab/aadhi-platform/pull/63): Connected web apps read the real records table and drop empty and control columns.
- [#62](https://github.com/aadhim-lab/aadhi-platform/pull/62), [#61](https://github.com/aadhim-lab/aadhi-platform/pull/61): Faster email content (thinking off, quick route), clean subjects, and background sending.
- [#58](https://github.com/aadhim-lab/aadhi-platform/pull/58): Agents really send email (`email_delivery.py`), fetch from connected systems and run tasks on schedule. "Not sent" is shown honestly.

**App Builder**
- [#68](https://github.com/aadhim-lab/aadhi-platform/pull/68): Builds survive deploys. The step in progress is checkpointed every 15 s, and a build resumes up to 8 times.
- [#59](https://github.com/aadhim-lab/aadhi-platform/pull/59): Streamed, step-wise builds with continuations and model fallback. Adds Store Kit for online stores, an APK workflow for Android and Flutter, and workspace links for agents instead of agent subdomains.

**Brand**
- [#56](https://github.com/aadhim-lab/aadhi-platform/pull/56): The aadhi.io tree mark everywhere on the web, including the favicon.

**Infrastructure (no code change)**
- n8n at `https://n8n.aadhi.io` and Hermes Agent as an always-on service, both on vps2 and wired to Aadhi Universe and Aadhi MCP. See [external agents](external-agents.md).
- An "Aadhi Universe" organization connected to the company ERP, with a 90-day write token for the agents.
- vps3 is set up as a second Ollama server, reachable only from vps1.

## 19 December 2026

- [#55](https://github.com/aadhim-lab/aadhi-platform/pull/55): Web agents and automation. Every agent takes tasks, schedules, agents in customers' systems, App Builder in the worker, live Agent Builder agents, and the AI models & plan page.
- [#54](https://github.com/aadhim-lab/aadhi-platform/pull/54): Accounts. Sliding sessions, email verification, roles, the 7-day trial, Razorpay and UPI payments, environments and the unified brand.
- [#53](https://github.com/aadhim-lab/aadhi-platform/pull/53): Multi-model AI routing, file and URL sources, and Aadhi Search.

## Not yet on the live branch

- [#49](https://github.com/aadhim-lab/aadhi-platform/pull/49): Aadhi Desktop (Windows) and Ask AI in the mobile browsers
- [#52](https://github.com/aadhim-lab/aadhi-platform/pull/52): Crypto and stock trading agent with paper trading
