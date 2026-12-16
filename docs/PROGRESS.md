# Development progress

## Milestone: Phase 0 + Phase 1 (2026-12-15)

Done:
- Architecture, threat model, three ADRs, feature maturity registry.
- `contracts`: OpenAPI 3.0/3.1 + JSON Schema, local `$ref` only, cycle/depth/node/size limits,
  3.0 → 2020-12 normalization, report of constructs the generator does not target.
- `generate`: boundary + one-factor-at-a-time + seeded random; validated against both contracts;
  contract-difference cases prioritized; coverage tags.
- `environments`: venv per SDK version, cache keyed by source hash + runtime, pip report hashes,
  freeze, approved source kinds, install failure as environment failure.
- `worker`/`execution`: long-lived worker per env, JSON lines, per-case timeout + restart,
  minimal env, socket guard, version check of installed package.
- `diff`: classification (confirmed regression by contract-change / sdk-change, existing baseline
  failure, potential behavioural difference, intentional change, flaky, inconclusive, environment
  failure) and release recommendation.
- `minimize`: validity- and signature-preserving reduction with budget.
- `regression`: pytest file per finding, compiled, verified in every environment.
- `report`: escaped, self-contained HTML + results.json.
- Example: payment API with two real SDK builds on pydantic 2.14.4.
- 43 tests (unit + integration), all passing on Windows 11 / CPython 3.14.6.

Measured (one laptop, not a benchmark): first run ~61 s (two venv installs), cached run ~4 s for
200 cases × 2 versions incl. repeats, reduction and regression verification.

## Milestone: Phase 2, developer tooling (2026-12-15)

Done:
- Typer CLI (`init`, `doctor`, `validate`, `run`, `replay`, `report`, `export`, `benchmark`, `version`),
  stable exit codes incl. 130 on Ctrl-C, `--json` output.
- Strict config: unknown top-level and `execution` keys rejected; `execution.cache_dir` for shared
  or CI-cached environments.
- Replay: re-executes stored cases plus reduced responses, re-validated against current contracts;
  compares finding IDs (resolved / persisting / new).
- Exports: JUnit XML, Markdown, SARIF 2.1.0.
- Secret redaction of diagnostic text (never of response bodies).
- Seeded-defect benchmark: 13 scenarios incl. 3 controls; 12/12 expected behaviours detected,
  0 unexpected findings. Measured on one laptop: ~24 s with warm venv cache, ~65 s cold.
- Regression tests now record `regression_reproduces` (fails exactly where the reduced case failed).
- Bug found by the benchmark and fixed: a version whose environment failed was treated as a passing
  reference, turning the next version's pre-existing failure into a "confirmed regression".
- Fixed: engine `pyproject.toml` referenced a README outside the package, breaking installs.
- 58 tests, all passing (Windows 11, CPython 3.14.6).

## Milestone: Phase 3, continuous integration (2026-12-15)

Done:
- `policy.py`: versioned, deterministic release policy (block/review/inconclusive handling,
  supported versions, exceptions with owner/created/expires/scope/approvers, expired exceptions
  reported and ignored, `block_new_only` against a baseline run). Replaces `diff.recommend`.
- `codevow run --baseline RUN_DIR` and `codevow compare OLD NEW [--fail-on-new]`.
- Exports and report show the policy evaluation; JUnit fails exactly the findings the policy blocks.
- Composite GitHub Action (`action.yml`): SHA-pinned actions, env-only input passing, venv cache,
  job summary, artifact, optional SARIF upload, exit code as the gate.
- Example PR workflow (base branch run + PR run) in `integrations/github/examples/`.
- Codevow's own CI: tests on Ubuntu + Windows × Python 3.12 + 3.14, benchmark, Action self-test on
  the payment example (must block), pip-audit of runtime dependencies.
- `CODEVOW_CACHE_DIR` environment variable.
- 79 tests passing locally (Windows 11, CPython 3.14.6). CI results on GitHub: see the Actions tab.

## Milestone: Phase 4, full-stack application (2026-12-15)

Done:
- `apps/api` (FastAPI 0.168, SQLAlchemy 2.1, Alembic): users, sessions, organizations, memberships
  with six roles, projects, runners, test runs, findings, audit events; one Alembic migration.
- Auth: registration, sign-in/out, session list and revocation; scrypt password hashing; HttpOnly
  SameSite=Lax cookies; per-session CSRF token plus Origin check; failed-login limiter.
- Authorization on every org-scoped route; non-members get 404; owner/last-owner rules.
- Runner tokens (hashed, shown once, optional project scope, revocable); result ingestion with
  schema validation, 10 MiB cap, idempotent retries, conflict detection, payload checksum.
- Read APIs: runs (filter, paginate), run detail, finding detail with history, releases with
  release-to-release comparison, dashboard, audit log. Structured errors with request ids,
  security headers, health and readiness endpoints.
- `codevow upload`: outbound upload, token from env only, refuses plain HTTP to remote hosts,
  sends only finding evidence unless `--include-all-cases`.
- `apps/web` (Next.js 16, React 19, Tailwind 4): homepage built around a recorded real run,
  security page, sign-up/in, org picker, dashboard with an accessible chart, test runs, run detail
  with compatibility matrix, finding explorer, releases, projects, runners, members, audit log,
  account sessions, light/dark theme. Planned features are listed as such and never linked.
- Verified end to end in a browser against the real API: sign-up, org/project/runner creation,
  two CLI uploads, duplicate and bad-token handling, every page rendered in dark and light.
- Bug found while verifying: HTML `pattern` with an unescaped `-` is invalid in the browser's
  `v` regex mode, silently disabling slug validation. Fixed.
- CI: API tests on SQLite (Linux, Windows) and PostgreSQL 17; web typecheck, build, npm audit.

## Milestone: Phase 5, commercial product (2026-12-15)

Done:
- Email behind one interface (console for development, SMTP for production, memory for tests):
  verification on sign-up, password reset (single use, 1 hour, signs out everywhere, no account
  enumeration), email invitations (7 days, must be accepted by the invited address).
- Notifications: in-app bell, plus email for confirmed addresses that opted in; sent on blocked
  uploads, new regressions versus the project's previous run, and exception requests.
- Shared reports: expiring (1-90 days), revocable read-only links with view counts, no-referrer
  and noindex, and no runner file paths.
- Exception registry: request from a finding, approval by a different admin or owner, at most 180
  days, revocable; runners fetch approved ones with `codevow exceptions pull`, and the engine reads
  them through `policy.exceptions_file`. Tested end to end: approved exceptions unblock a real run.
- Plans and usage: proposed entitlements per plan, server-side limits in `billing_mode=enforce`
  (402 `plan_limit`), usage page. Provider-neutral signed billing webhook with replay window and
  idempotent event storage; manual `set-plan`. No provider integrated or activated.
- Privacy: owner data export, deletion of runs, projects, organizations and accounts (with sole
  owner protection), per-org retention with a daily `codevow-api purge`; upload strips runner file
  paths, including inside tracebacks.
- Deployment: non-root Dockerfiles for API and web, Docker Compose stack with PostgreSQL and a
  migration step, `.env.example`, CI job that builds, starts and smoke-tests the stack.
- Monitoring: Prometheus-format `/api/v1/metrics` behind a token, operations runbook with backup and
  restore commands.
- Bugs found and fixed: the failed-login limiter was shared across app instances (now per app);
  the path scrubber treated `s://` in URLs as a drive letter.
- Browser check against the real API: share link opened signed out, email verification through the
  console backend, exception request with self-approval correctly unavailable, plan page.

## Milestone: Phase 6, intelligence (2026-12-15)

Done:
- `analysis.py` (deterministic, every run): contract diff with client risk, coverage of risky changes
  by the run, triggering paths per failure, grouping of combined failures (closes the composite
  signature backlog item), experimental transparent priority score. In report, Markdown, web app.
- `llm.py` + `codevow explain`: provider-neutral (Ollama, any OpenAI-compatible server), local only
  unless `--allow-remote` (HTTPS required), `--dry-run` shows the exact evidence, fenced untrusted
  evidence, strict JSON validation, unknown ids dropped, suggestions checked against the contract,
  fixed "not verified" label, never affects verdicts.
- Insights API and page: recurring findings, open/resolved, median days to resolve, per-version counts.
- Fixed before starting: pip freeze leaked `file:///home/...` paths into uploads (freeze was also split
  on whitespace); the privacy test now checks POSIX paths and `file:` URLs.

Not done in Phase 6:
- Evaluation with real models (only a fake model server is exercised in tests).
- Adapter drafting assistance; historical regression prediction; risk-guided generation experiments.
- AI inside the web app (explanations are produced on the runner, then uploaded with the results).

## Milestone: real SDK case study, qdrant-client (2026-12-16)

Done: `examples/case-studies/qdrant` (spec fetch pinned by commit and sha256, adapter driving the real
client over httpx MockTransport) and `docs/case-studies/qdrant.md`. Findings verified by hand.
Engine fixes it forced: union-aware default pydantic signature, root-cause table (report, Markdown,
CLI, web), `execution.max_reductions` (20.5 min -> 2 min), well-formed values for known formats,
OpenAPI 3.0 bare-`nullable` read as null with notes in results and report.
Not in CI: needs grpcio/numpy environments and network for the specs.

## Milestone: Phase 7.2, OIDC single sign-on (2026-12-16)

Done:
- Per-organization OpenID Connect connection (owners), discovery and JWKS fetched through an
  SSRF guard (https, public addresses, no redirects, 1 MiB cap), client secret encrypted with
  `CODEVOW_SECRET_KEY` (new dependency: `cryptography`).
- Authorization code + PKCE, browser-bound state cookie, nonce, single-use attempts; RS256/PS256/ES256
  signature verification with key rotation; issuer, audience, azp, expiry checks.
- Subject-based identity links; explicit linking by signed-in users; invitation-gated sign-up; no
  account takeover by email claims (tested); optional "SSO required" with owner break-glass.
- Web: SSO sign-in, owner settings panel, linked sign-ins on the account page, guidance on
  `sso_required` errors. `scripts/dev-oidc-provider.py` for local demos.
- 17 tests against a fake provider (real RSA signatures); browser check through the Next.js proxy:
  configure, link, sign out, sign in with SSO only.

Next Phase 7 items: hardened container runner, organization-wide policy defaults, SAML/SCIM on demand.

## Milestone: Phase 7.1, JavaScript/TypeScript SDKs (2026-12-15)

Started on request before the validation experiment produced demand evidence (the spec puts
Phase 7 after validation); this item was chosen because it widens the market without enterprise
customers.

Done:
- `sdk.language: javascript`: npm or local-folder sources (packed, then installed), one
  `node_modules` per version, `--ignore-scripts` (tested: postinstall does not run), npm lock
  integrity and dependency list recorded.
- Node worker (`node/worker.mjs`, stdlib only): same protocol, SDK module passed to the adapter,
  network blocked best effort, console output kept off the protocol, timeouts and restarts.
- `raw_body` in every mock response so SDKs parse the exact JSON text (large integers).
- JavaScript regression tests as `node:test` files, verified in every environment.
- `examples/js-payment-api` (zod 4 SDK builds): same regressions as the Python example, plus a real
  one found by Codevow: zod rejects integer ids above 2^53 - 1 that the contract allows.

Next Phase 7 items (proposed order): OIDC single sign-on, hardened container runner
(`--network none`, read-only, non-root, resource limits), organization-wide policy defaults.

## Milestone: validation experiment, technical part (2026-12-15)

Done:
- `benchmarks/real-packages`: pydantic 1.10.27 / 2.14.4 and marshmallow 3.26.2 / 4.4.0 from PyPI,
  5 scenarios incl. a control; 6/6 expected findings, 0 unexpected. First real use of PyPI sources
  (artifact hashes recorded from pip's install report).
- Shows what a schema diff cannot: a dependency upgrade with an unchanged contract (r5), a
  "usually safe" field addition that strict decoders reject (r3), silent truncation (r2).
- Analysis fixes found by it: integer -> number no longer reported as narrowing; unknown-field
  triggers point at the field; changes rated safe but contradicted by execution are flagged.
- `docs/validation`: plan with continue/rethink criteria, sourced evidence and competitive notes,
  interview guide, outreach rules and templates, demo script, pilot offer, tracker.

Not done (needs the founder): contacting maintainers, conversations, trials on real vendor SDKs,
pilot pricing reactions. Probe of marshmallow 3.26 vs 4.4 found no decoding difference in the
behaviours tested; marshmallow 2.x cannot be installed on Python 3.12+.

## Backlog (next, in order)

Phase 7 (enterprise, only after validated demand): more SDK languages, SSO/SCIM, private
deployments, advanced governance, hardened hosted execution.

Not done in Phase 5:
- A real payment provider adapter and checkout (blocked on provider eligibility and legal/tax setup).
- Slack, Teams, Linear, Jira integrations; webhook notifications.
- Expiring-exception reminders (needs a scheduler; `purge` runs daily and could host it).
- Playwright end-to-end tests (flows verified manually in a browser).
- MFA, SSO, SCIM.
- Image digests pinned in Dockerfiles; production hosting choice and recovery objectives.

Not done in Phase 4:
- Email verification, password reset, invitations (need an email transport).
- GitHub OAuth, SSO.
- Runner job leasing and heartbeats (runners only upload today).
- Finding actions in the UI (assign owner, comments, exceptions, linked issues).
- Command search, notifications, saved matrix views, matrix virtualization, per-case drill-down
  (only finding evidence is uploaded by default).
- Playwright end-to-end tests and frontend unit tests (the flow was verified manually in a browser).
- Data retention controls and org/project deletion.

Not done in Phase 3:
- GitHub App (PR comments, check runs); the Action uses the job summary instead.
- GitLab / generic CI templates (the CLI + exit codes work anywhere; no template yet).
- Branch protection on `main`, secret scanning, Dependabot: repository settings for the owner.
- Release workflow (versioned artifacts, SBOM, PyPI publishing) - needs approval to publish.
- Lint/format/type-check gates (ruff, mypy) not yet set up.

Carried over (not done in Phase 2):
- Robustness mode (invalid inputs), reported separately.
- Group composite signatures (e.g. `payment_id + status`) as related findings.
- Bounded unrolling for recursive schemas.
- Hash-checked PyPI installs; per-version Python runtime selection. The PyPI source path is still
  untested.
- Benchmark baselines (random-valid, boundary-only generators) for comparison; real-package
  benchmark with appropriately licensed public SDKs.
- Separate public example repositories (only in-repo examples exist).
- Hypothesis as an additional case source.

## Known limitations
- Only response decoding is tested; request serialization is not.
- Behavioural differences are only computed against the oldest ready version.
- Status code / headers in the mock response are fixed per operation (one status per run).
- `format` values are only asserted where jsonschema has a checker installed (`date-time` needs
  `rfc3339-validator`); unasserted formats are listed in the report.
- Not a sandbox (see threat model). No container runner yet.
- No LICENSE chosen yet: founder decision.
