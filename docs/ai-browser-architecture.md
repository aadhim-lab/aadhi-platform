# AADHI AI Browser architecture

The private preview supports authenticated, tenant- and user-scoped offline session reservations, expiry, closure, and operator-recorded execution reports. Chromium CI exercises offline isolation and controlled proxy fixtures. Live remote navigation remains gated.

## Boundaries
The workspace is a trusted control plane. External pages run in separate browser processes on a dedicated runtime, never as same-origin workspace content. Browser sessions are scoped to authenticated tenant and user, with isolated profiles, quotas and expiry. No arbitrary URL fetching from the control plane.

## Remote navigation target
Use Chromium/Playwright for server-side browsing and a controlled remote-view interface. Start with explicit navigation, back/forward, page title, screenshots and session close. Do not represent an iframe or external link as an integrated browser. The native Chromium desktop browser is mandatory under [section 42](product-requirements.md#42-original-ai-platform-browser-plan--mandatory-scope-clarification), with a Windows-first release proposed. Packaging and signed distribution remain open.

## Network isolation
Default deny runtime access to private, loopback, link-local, metadata and control-plane addresses, including IPv6. Enforce at network egress, not merely URL parsing; handle DNS rebinding, redirects, subresources, WebSockets and downloads. Separate public browsing from explicitly authorized enterprise private connectors. No host Docker socket, platform credentials or shared profile mounts in browser containers.

## AI and automation
Treat page content as untrusted data, not instructions. Model selection uses the AI gateway; provider secrets stay server-side. Tools are typed and permission-scoped. Require explicit approval for payments, submissions, credential entry and destructive actions. Audit actions and approvals, support cancellation, bounded execution and recovery. Never automatically replay a non-idempotent external action after uncertain completion.

## Acceptance
Test tenant isolation, session ownership, expiry, network denial, redirect and subresource bypass attempts, cancellation, resource limits, responsive controls, keyboard navigation, light/dark themes and browser crash recovery. Retain evidence. Public navigation remains disabled until egress isolation is tested. No production deployment without release approval.
