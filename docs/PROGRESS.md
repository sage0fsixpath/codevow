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

## Backlog (next, in order)

Phase 3 (CI):
1. GitHub Action wrapping `codevow run` + `export`, uploading SARIF and the report artifact.
2. Policy engine: exceptions with owner, scope and expiry; expired exceptions never suppress.
3. Baseline comparison against a stored run of the default branch.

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
