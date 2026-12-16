# Changelog

## 0.1.0.dev0 (unreleased)
- Case study on qdrant-client; root-cause table, union-aware pydantic signatures, reduction budget
  (`execution.max_reductions`), well-formed values for known string formats, OpenAPI 3.0 bare-nullable notes.
- Phase 7.2: OpenID Connect single sign-on per organization (PKCE, signed ID tokens, subject-based
  linking, invitation-gated sign-up, optional enforcement with owner break-glass), dev provider script.
- Phase 7.1: JavaScript/TypeScript SDK support (npm environments without install scripts, Node
  worker, `node:test` regression tests, `examples/js-payment-api`); mock responses carry `raw_body`.
- Phase 6: deterministic analysis (contract diff, coverage, triggers, grouping, priority), optional
  local-first `codevow explain`, history insights.
- Fix: uploads no longer include local `file://` paths from pip freeze.
- Phase 5: email verification, password reset, invitations, notifications, shared report links,
  exception registry with approval and `codevow exceptions pull`, plans/usage/limits, signed billing
  webhook (inactive), data export/deletion/retention, Docker Compose deployment, metrics, runbooks.
- Phase 4: control plane API (auth, organizations, roles, runners, ingestion, releases, audit log),
  `codevow upload`, and the Next.js web app with dashboard, matrix and finding explorer.
- Phase 3: release policy engine with expiring exceptions, `--baseline` and `compare`, GitHub
  Action, CI for Codevow (tests on Linux + Windows, benchmark, Action self-test, pip-audit).
- Phase 2: `codevow` CLI, replay, JUnit/Markdown/SARIF export, strict config, redaction,
  seeded-defect benchmark (13 scenarios).
- Fix: failed environments are no longer used as a passing reference when classifying.
- Phase 1 engine: contract parsing, seeded case generation, per-version SDK environments, worker
  execution, differential classification, failure minimization, verified regression tests, HTML report.
- Example: `examples/payment-api`.
