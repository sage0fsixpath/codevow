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

## Backlog (next, in order)

Phase 2 (developer tooling):
1. Typer CLI: `init`, `doctor`, `validate`, `run`, `replay`, `report`, `export`; Rich output.
2. Config schema with precise error locations.
3. `replay`: rerun stored cases / regression tests against a new SDK build.
4. Robustness mode (invalid inputs), reported separately from contract-valid findings.
5. Group composite signatures (e.g. `payment_id + status`) as related findings.
6. Bounded unrolling for recursive schemas (currently rejected with a clear error).
7. JUnit XML + Markdown + SARIF exports.
8. Benchmark suite with seeded defects (null, missing field, precision, default value, dependency
   failure, nondeterminism, intentional change) and baselines (random-valid, boundary-only).
9. PyPI source with exact pins + hash-checked installs; Python runtime selection per version.

Phase 3: GitHub Action, policy engine (exceptions with owner/expiry), baseline comparison.

## Known limitations
- Only response decoding is tested; request serialization is not.
- Behavioural differences are only computed against the oldest ready version.
- Status code / headers in the mock response are fixed per operation (one status per run).
- `format` values are only asserted where jsonschema has a checker installed (`date-time` needs
  `rfc3339-validator`); unasserted formats are listed in the report.
- Not a sandbox (see threat model). No container runner yet.
- No LICENSE chosen yet: founder decision.
