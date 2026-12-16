# Feature maturity registry

| Feature | Maturity |
|---|---|
| Contract parsing (OpenAPI 3.0/3.1, JSON Schema, local refs) | Alpha |
| Schema-aware case generation (seeded) | Alpha |
| Python SDK environments (local source, PyPI pins) | Alpha (PyPI path untested in CI) |
| Adapter interface | Alpha |
| In-process mock transport (via adapter) | Alpha |
| Differential comparison + classification | Alpha |
| Failure minimization | Alpha |
| Regression test generation (pytest) | Alpha |
| HTML / JSON report | Alpha |
| CLI (`init`, `doctor`, `validate`, `run`, `replay`, `report`, `export`) | Alpha |
| Exports: JUnit XML, Markdown, SARIF | Alpha |
| Secret redaction in diagnostics | Alpha |
| Seeded-defect benchmark | Alpha |
| Robustness (invalid input) testing | Planned |
| Release policy engine (exceptions, expiry, supported versions, baseline) | Alpha |
| Baseline comparison (`--baseline`, `compare`) | Alpha |
| GitHub Action (composite) | Alpha |
| GitHub App (PR comments, checks), GitLab templates | Planned |
| Control plane API (auth, orgs, roles, runners, ingestion, history) | Alpha |
| Web app (dashboard, matrix, finding explorer, releases, admin pages) | Alpha |
| Email verification, password reset, invitations | Alpha |
| Notifications (in-app, email) | Alpha |
| Shared report links | Alpha |
| Exception registry with approval, `exceptions pull` | Alpha |
| Plans, usage, entitlement enforcement | Alpha (prices are proposals) |
| Billing provider integration, checkout | Planned (not activated) |
| Data export, deletion, retention purge | Alpha |
| Docker Compose self-hosting, metrics, runbooks | Alpha (CI smoke-tested, not run in production) |
| OIDC single sign-on (per organization, optional enforcement) | Alpha |
| SAML, SCIM, MFA | Planned |
| Runner job leasing / heartbeats | Planned |
| Deterministic analysis (contract diff, coverage, triggers, grouping) | Alpha |
| Priority score | Experimental |
| AI explanations (`codevow explain`, local-first) | Experimental (not evaluated with real models) |
| History insights | Alpha |
| JavaScript / TypeScript SDKs (npm, Node worker) | Alpha |
| Other languages (Go, Java, C#, Ruby, ...) | Planned |
| Container / microVM isolated runner | Planned |
