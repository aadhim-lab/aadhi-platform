# Accounts, trials, billing and environments

## Domains

| Host | Serves |
|---|---|
| `aadhi.io` | Company site: product, plans, downloads, policies (canonical URL for the marketing pages) |
| `aadhi.online` | The workspace. `/` redirects to `/workspace` (`AADHI_APP_HOSTS`) |
| `aadhi.shop` | Marketplace (`AADHI_SHOP_HOSTS`) |

Policies live at `/privacy`, `/data-policy`, `/terms`, `/refunds` and `/acceptable-use` on every host.

## Sessions

Sign-in tokens have a sliding expiry: every authenticated request extends the session to
`AADHI_SESSION_IDLE_HOURS` (default 12) from now, capped at `AADHI_SESSION_MAX_DAYS` (default 30)
after sign-in. `GET /api/session` reports the remaining time and `POST /api/session/refresh`
renews it without changing the token (the desktop app and the web app call it while active).
The web app keeps the token in `localStorage` when "Keep me signed in" is ticked (default),
so all tabs share one sign-in; sign-out in one tab signs out the others.

## Email verification

`AADHI_EMAIL_VERIFICATION=auto` (default) enforces verification once SMTP is configured.
Unverified people can read their workspace but every write returns `403 {"code": "email_unverified"}`.
The link `https://aadhi.online/workspace?verify=<token>` works for 48 hours; `POST /api/verify-email/resend`
sends a new one (5 per hour). Accounts created before this release are treated as verified.
Every email is recorded in `email_outbox` (visible at `/admin`), delivered or not.

## Roles

| Role | Can |
|---|---|
| owner | everything, including role changes, ownership transfer and closing the organization |
| admin | approve and run, manage the team (invite members and viewers), billing, environment |
| member | create and change work; no approvals |
| billing | read-only workspace plus plan, payments and invoices |
| viewer | read-only |

Writes from viewer and billing roles are refused centrally (`403 {"code": "read_only_role"}`),
except billing endpoints for the billing role and the AI assistant.

Invitations: owners and admins invite from **Team**. Each invitation is bound to one email
address and one role, is emailed as a link (`/workspace?invite=<code>`), works once and expires
after `AADHI_INVITATION_DAYS` (default 7). A new person creates their account from the link without
creating an organization; an existing account signs in and joins. Accepting proves the email address.

## Trial lifecycle

1. Sign-up starts a `trial` of `AADHI_TRIAL_DAYS` (7) at once: an email address and a password are enough, and work can begin
   straight away. The confirmation link is sent in the background. The address must be confirmed within `AADHI_CONFIRM_EMAIL_HOURS`
   (72); after that the workspace is read-only until it is. Inviting people, publishing an app, changing the environment and mail
   sent by Aadhi for the organization need a confirmed address from the start. If the mail server refuses the link, nobody is locked
   out: the worker tries again and sends every missed link once mail works, and operators see a red warning on every page.
   Accounts from before this change that are still `pending_verification` start their trial at the next visit.
2. `AADHI_TRIAL_REMINDER_DAYS` (2) before the end, owners and billing contacts get an email and a notification.
3. At the end the subscription becomes `expired`: reads work, writes return `402 {"code": "subscription_expired"}`.
   From that second nothing of the organization runs, so nothing costs money: schedules, queued runs, built agents, goals, app builds,
   approved batches, MCP and the OpenAI-compatible API are paused (`accounts.paused_tenants()`), and every AI call is refused
   (`accounts.require_plan()`). Results can still be read, and published sites stay online. With a plan, queued work goes on and
   schedules start again at their next regular time; missed times are not made up. An app build that was being written has to be
   started again and keeps its finished steps. The same holds when a paid period lapses.
4. `AADHI_TRIAL_RESET_GRACE_DAYS` (3) later, workspace data is deleted (`accounts.reset_workspace_data`):
   tasks, plans, runs, schedules, agents, connectors, artifacts, sites and browser sessions. Accounts,
   memberships, subscriptions, billing orders, settings and audit history are kept. An email confirms it.

Paid plans get the same reminder and read-only state when a period lapses, but are never reset.
The worker runs `accounts.sweep()` every 5 minutes; operators can run it from `/admin`.
Organizations that existed before this release are `complimentary` (no end date).

## Operators

`AADHI_PLATFORM_ADMINS` (default `admin@aadhi.io,ops@aadhi.io,finance@aadhi.io`) lists the Aadhi staff who
use `/admin`. An address only gets operator rights after its owner confirms the mailbox with the emailed link
(or for an account that existed before this release), so nobody can claim operator access by registering one of
these addresses while email delivery is off.

## Quotes and payments

Aadhi shows no prices, on the website or in the workspace. Each plan has a **Request for quote** button.

* **In the workspace** (**Plan & billing**): the request is stored as a billing order with the status `quote_requested`.
  The operator (`AADHI_BILLING_CONTACT`) and the customer each get an email.
* **On aadhi.io**: the request is stored in `access_requests` with the kind `quote`, and the operator gets an email.
  Only operators can list these requests.

The operator emails the quote. When the money arrives, the operator selects **Mark paid** at `/admin` and enters
the amount received, including GST (`AADHI_BILLING_GST_PERCENT`).

Seller details default to Aadhi Universe and `admin@aadhi.io`; set `AADHI_BILLING_ADDRESS` and
`AADHI_BILLING_GSTIN` when available. Razorpay links and UPI orders created while prices were public can still
be settled; new ones cannot be created.

A paid order activates or extends the plan (30 or 365 days), switches the organization's AI plan to
premium routing, numbers the invoice (`AADHI/<year>/<n>`) and emails the payer. Invoices can be
printed or saved as PDF from **Plan & billing**.

## Environments

Each organization runs in `sandbox` (default), `dev`, `test` or `prod`, chosen by an owner or admin in
**Workspace settings**. Moving out of sandbox requires confirming the customer-responsibility terms; the
person, time and policy version are recorded. The current environment shows as a chip on every page and
is available to other modules through `accounts.environment(tenant)`.

## Password reset and the operator back office

- **Forgot password** (sign-in page): `POST /api/password/forgot {email}` always answers `{"requested": true}`, so it never reveals whether an address has an account. A one-time link (`/workspace?reset=…`, valid 1 hour, at most 5 an hour per account) is emailed. `POST /api/password/reset/peek {token}` shows which account the link is for, and `POST /api/password/reset {token, password}` sets the new password. It also signs out every device, confirms the email address (the link proves the mailbox) and sends a "password changed" notice.
- **Operator admin → Users** (platform admins only): search by email, then **Send password reset** (emailed to the customer; when mail can't be delivered the operator gets the one-time link to pass on), **Confirm email**, **Sign out everywhere**, and **Suspend / Restore**. A suspended account is signed out and can't sign in or reset its password. Operators never see or set a customer's password.
- **Operator admin → Organizations → Details**: plan and status, environment, AI requests in the last 30 days, stored records by area, members (role, email status, last sign-in, with the same support actions), open invitations, payments and the activity log.
- Every operator action is written to `account_events` for the customer's organizations.
- API: `GET /api/admin/users?q=`, `POST /api/admin/users/{id}/password-reset|verify-email|sign-out`, `POST /api/admin/users/{id}/suspension {suspended, reason}`, `GET /api/admin/organizations/{id}`.
