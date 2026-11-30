# Identity and organization access

The private workspace supports registration, password sign-in, sign-out, and
server-side tenant membership checks. Sign-in issues a one-hour bearer token.
The workspace holds the token in memory and sign-out revokes it. Passwords,
session tokens, and invitation codes are hashed before persistence.

| Role | Workspace access |
|---|---|
| Member | Use tenant features permitted by the API, including drafts, run results and personal browser reservations |
| Admin | Member access plus team roster, plan review, execution, scheduling, artifact generation and automation controls |
| Owner | Admin access plus team invitations, role changes for existing teammates, and team access history |

An owner issues a one-time invitation code for a specific account email. The
recipient signs in and redeems the code within 24 hours to join as a member.
Only owners can list or revoke pending codes and read the latest 50 team
audit events. Audit entries contain account and action metadata.

SQLite and PostgreSQL are covered by CI. Enterprise SSO, email verification,
native browser sign-in, and platform-wide audit history remain open. See
[architecture](architecture.md) and [requirements traceability](requirements-traceability.md).
