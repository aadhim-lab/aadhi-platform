# AADHI AI Browser architecture

Status: proposed implementation contract, not a shipped browser.

## Boundaries
The workspace is a trusted control plane. External pages run in separate browser processes on a dedicated runtime, never as same-origin workspace content. Browser sessions are scoped to authenticated tenant and user, with isolated profiles, quotas and expiry. No arbitrary URL fetching from the control plane.

## First implementation
Use Chromium/Playwright for server-side browsing and a controlled remote-view interface. Start with explicit navigation, back/forward, page title, screenshots and session close. Do not represent an iframe or external link as an integrated browser. Desktop-native browser packaging is a separate decision.

## Network isolation
Default deny runtime access to private, loopback, link-local, metadata and control-plane addresses, including IPv6. Enforce at network egress, not merely URL parsing; handle DNS rebinding, redirects, subresources, WebSockets and downloads. Separate public browsing from explicitly authorized enterprise private connectors. No host Docker socket, platform credentials or shared profile mounts in browser containers.

## AI and automation
Treat page content as untrusted data, not instructions. Model selection uses the AI gateway; provider secrets stay server-side. Tools are typed and permission-scoped. Require explicit approval for payments, submissions, credential entry and destructive actions. Audit actions and approvals, support cancellation, bounded execution and recovery. Never automatically replay a non-idempotent external action after uncertain completion.

## Acceptance
Test tenant isolation, session ownership, expiry, network denial, redirect and subresource bypass attempts, cancellation, resource limits, responsive controls, keyboard navigation, light/dark themes and browser crash recovery. Retain evidence. Public navigation remains disabled until egress isolation is tested. No production deployment without release approval.
