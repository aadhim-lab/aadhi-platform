# Identity and organization access

The private workspace supports registration, password sign-in, sign-out, and
server-side tenant membership checks. Sign-in issues a bearer token with a sliding expiry (12 idle hours, 30 days at most; see [accounts and billing](accounts-and-billing.md)).
The workspace keeps the token in browser storage and sign-out revokes it. Passwords,
session tokens, and invitation codes are hashed before persistence.

| Role | Workspace access |
|---|---|
| Member | Use tenant features permitted by the API, including drafts, run results and personal browser reservations |
| Admin | Member access plus team roster, plan review, execution, scheduling, artifact generation and automation controls |
| Owner | Admin access plus team invitations, role changes for existing teammates, and team access history |

Owners (any role) and admins (members and viewers) issue one-time invitations
for a specific email address. The invitation is emailed as a link and works for
7 days. Owners and admins can list or revoke pending invitations; only owners
read the latest 50 team audit events. Billing and viewer roles are read-only. Audit entries contain account and action metadata.

SQLite and PostgreSQL are covered by CI. Email verification, invitation roles and billing are described in [accounts and billing](accounts-and-billing.md). Enterprise SSO,
native browser sign-in, and platform-wide audit history remain open. See
[architecture](architecture.md) and [requirements traceability](requirements-traceability.md).
