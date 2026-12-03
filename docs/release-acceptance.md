# Release acceptance criteria

## UI
Use supplied AADHI logo assets and blue-purple brand palette. Responsive layouts at 360, 768, 1024 and 1440 CSS pixels; light/dark themes; keyboard navigation, visible focus, accessible contrast, reduced motion, loading/error/empty states. Consistent navigation across website, workspace, marketplace, studio and control towers. No dummy actions presented as working features.

## Repository and release
One monorepo. Review changes, run lint, type checks, unit/integration tests, browser tests, dependency and secret scanning, container builds and deployment smoke tests. Verify the existing catalogue and reconcile it against the required 160 functional agents. Track planned, implemented and independently validated capabilities. Require tenant isolation and permission tests, trial expiry, billing verification, backup/restore and rollback checks before production. Payment live mode disabled until provider selected. Preserve legacy deployment until explicit cutover approval.

These are acceptance requirements, not evidence of completed tests.
