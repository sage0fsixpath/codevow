# Changelog

## 0.1.1 (2026-12-16)
- Licensed under the Apache License 2.0 (`LICENSE`, `NOTICE`); package metadata declares `Apache-2.0`
  and the Python distributions include the license text.

## 0.1.0 (2026-12-16)

First public release. Alpha: interfaces may change; see `docs/feature-maturity.md`.

### Engine and CLI (`packages/engine`, `codevow`)
- Runs real SDK versions (Python, and JavaScript/TypeScript via Node) against schema-valid responses
  generated from OpenAPI 3.0/3.1 or JSON Schema contracts; classifies disagreements; reduces each
  failure to a small reproducer; writes and verifies a regression test (pytest or `node:test`).
- Release policy with expiring, owned exceptions; `--baseline` and `compare` for base-branch runs.
- Deterministic analysis: contract changes with client risk, coverage of risky changes, triggering
  paths, root causes across findings and versions, experimental priority score.
- Reports: HTML, JSON, Markdown, JUnit XML, SARIF. Commands: `init`, `doctor`, `validate`, `run`,
  `replay`, `compare`, `report`, `export`, `upload`, `exceptions pull`, `explain` (optional, local-first
  AI hypotheses), `benchmark`, `version`.
- Isolation: one environment per SDK version, minimal environment variables, best-effort network
  block, npm installs without lifecycle scripts. Not a security sandbox.

### Control plane and web app (`apps/api`, `apps/web`)
- Accounts (email verification, password reset), OIDC single sign-on per organization, organizations
  with six roles and invitations, projects, runner tokens, result upload, compatibility matrix,
  finding explorer, releases, insights, notifications, expiring share links, exception approvals,
  plans and usage (billing not active), data export and deletion, retention, audit log.
- Self-hosting with Docker Compose and PostgreSQL; metrics endpoint; operations runbook.

### Integrations and evidence
- GitHub Action (`uses: sage0fsixpath/codevow@v0.1.0`) and an example pull-request workflow.
- Seeded-defect benchmark (12/12 expected findings) and real-package benchmark (6/6, pydantic and
  marshmallow from PyPI); case study on qdrant-client.

### Fixes since development started
- Failed environments are no longer used as a passing reference when classifying.
- Uploads no longer include local `file://` paths from pip freeze or tracebacks.
- Union-aware default signature for pydantic errors; known string formats get well-formed values;
  OpenAPI 3.0 bare `nullable` read as null and noted.

### Known limitations
- No license file yet: the code is published but not licensed for reuse until one is chosen.
- Not published to PyPI or npm; install from the repository (see README).
- AI explanations not evaluated with real models; SSO tested against fake and development providers only.
