# Codevow

**Know what breaks before you ship.**

Codevow runs your real SDK versions against schema-valid API responses, finds the versions that
disagree, shrinks each failure to a small reproducer and writes a regression test for it.
Verdicts come from observed execution, not from predictions.

> Status: **v0.1.1, alpha** ([changelog](CHANGELOG.md)). The engine and `codevow` CLI work end to end
> for Python and JavaScript/TypeScript SDKs ([docs/javascript.md](docs/javascript.md)), with a GitHub
> Action and a self-hostable team web app. Maturity per feature: [docs/feature-maturity.md](docs/feature-maturity.md).

Install the CLI (not on PyPI yet):

```powershell
pip install "git+https://github.com/sage0fsixpath/codevow@v0.1.1#subdirectory=packages/engine"
```

## Five-minute example

Requires Python 3.11+ and internet access (or a warm pip cache) the first time, to install pydantic
into the two example SDK environments.

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install -e "packages/engine[dev]"
.venv\Scripts\codevow run examples/payment-api/codevow.yaml
```

What happens (`examples/payment-api`):

1. The **baseline** contract (OpenAPI 3.0) says `payment_id` is a string. The **candidate**
   contract (OpenAPI 3.1) allows a string *or* an integer, and adds `status: refunded`.
2. Codevow generates 200 seeded, schema-validated responses from both contracts.
3. It builds one venv per SDK version (`example-payment-sdk` 1.0.0 and 2.0.0, both real packages
   using pydantic 2.14.4) and pushes every response through each SDK's real decoding code via a
   mock transport.
4. Result (exit code 1, policy says block):
   - `1.0.0` **confirmed regression**: `payment_id:string_type` on integer IDs, reduced to
     `{"payment_id": 2, "amount": 1, "status": "failed"}`; 2.0.0 decodes it.
   - `1.0.0` **confirmed regression**: `status:literal_error` on `"refunded"`.
   - `2.0.0` **potential behavioural difference**: it strips whitespace from strings, which 1.0.0
     did not. Codevow does not call that a bug; a maintainer decides (or lists it under
     `policy.expected_differences`).
5. `report.html`, `results.json` and one verified pytest file per finding land in
   `examples/payment-api/.codevow/runs/<run-id>/`. Each test is checked to fail on the broken
   version and pass on the fixed one.

Runs are deterministic: the same seed gives the same cases, finding IDs and reductions.

## CLI

| Command | What it does |
|---|---|
| `codevow init [DIR]` | Write a starter `codevow.yaml` and adapter template |
| `codevow doctor [CONFIG]` | Check Python, venv, pip, dependencies, disk, and optionally a config |
| `codevow validate CONFIG` | Check config and contracts, preview generated cases; executes no SDK code |
| `codevow run CONFIG [--json] [--quiet] [--out DIR] [--baseline RUN_DIR]` | Full run: generate, execute, classify, reduce, report |
| `codevow replay RUN_DIR [--config CONFIG]` | Re-execute a stored run's cases and reduced responses (e.g. after a fix); reports resolved / persisting / new findings |
| `codevow compare OLD_DIR NEW_DIR [--fail-on-new]` | Compare two runs by stable finding ID (new / resolved / persisting) |
| `codevow report RUN_DIR` | Re-render `report.html` from `results.json` |
| `codevow export RUN_DIR [-f junit\|markdown\|sarif\|all]` | JUnit XML for CI, Markdown for PR comments, SARIF for code scanning |
| `codevow benchmark [MANIFEST]` | Run the seeded-defect benchmark ([benchmarks/README.md](benchmarks/README.md)) |
| `codevow upload RUN_DIR --server URL --project SLUG [--release V]` | Upload a run to a Codevow server (token from `CODEVOW_TOKEN`; only finding evidence by default) |
| `codevow exceptions pull --server URL --project SLUG [--out FILE]` | Fetch exceptions approved in the web app; point `policy.exceptions_file` at the file |
| `codevow explain RUN_DIR [--dry-run] [--provider ollama\|openai] [--model M]` | Optional: AI hypotheses about findings from a local model, labelled and never part of the verdict ([docs/intelligence.md](docs/intelligence.md)) |
| `codevow version` | Print the version |

`--json` writes a machine-readable summary to stdout and progress to stderr. Config files are
strict: unknown keys are rejected so typos do not silently change a run. Error messages, tracebacks
and install logs are redacted for common secret formats before anything is written
(`redaction: false` turns this off); response bodies are evidence and are never altered.

## Release policy

`policy:` in `codevow.yaml` turns findings into a decision. It is versioned (`policy_version` in
results) and deterministic: same findings, policy and date give the same decision.

```yaml
policy:
  block_confirmed_regressions: true   # default
  inconclusive_result: error          # error (exit 3) | review (exit 0) | block (exit 1)
  supported_versions: ["2.0.0"]       # findings in other versions are recorded, never block
  block_new_only: false               # with --baseline: regressions already on the base branch only need review
  expected_differences:               # declared behaviour changes -> "intentional change"
    - {sdk_version: "2.0.0", observation: description, reason: "2.0 strips whitespace"}
  exceptions:                         # temporary waivers for specific findings
    - finding: CV-05C31C27
      sdk_version: "1.0.0"            # optional scope
      reason: "1.0 is sunset; customers migrated by end of January"
      owner: alice
      created: 2026-12-15
      expires: 2027-01-31             # after this date the exception is ignored and the finding blocks again
      approved_by: [bob]              # optional
```

Every applied and every expired exception is listed in the report, the Markdown summary and
`results.json`. An expired exception never silently suppresses a finding.

## CI

GitHub Actions: see [docs/github-actions.md](docs/github-actions.md). Any other CI: run
`codevow run` then `codevow export`; use the exit code.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | No policy violation (safe under tested conditions, or review required) |
| 1 | Policy violation (confirmed regression and `block_confirmed_regressions: true`) |
| 2 | Invalid configuration or contract |
| 3 | Insufficient evidence (environment failure, timeout, flaky result) |
| 130 | Cancelled (Ctrl-C); workers are stopped, nothing is written |

## Writing an adapter

An adapter tells Codevow how to push a response through your SDK. It runs inside the SDK's own
environment. See [examples/payment-api/adapter.py](examples/payment-api/adapter.py).

```python
class Adapter:
    def initialize(self, config): ...
    def decode_response(self, response): ...   # {"status", "headers", "body"} -> SDK object
    def normalize_result(self, result): ...    # SDK object -> plain data
    def extract_observations(self, result): ...# plain data -> {name: JSON value} to compare
    def failure_signature(self, exc): ...      # optional: stable id for "the same failure"
```

Create a fresh client per call. Make `failure_signature` independent of input values (the default
is exception type + innermost function), so reduction can keep "the same failure" while changing
values.

## Trust model, briefly

SDK and adapter code never run inside the engine process. They run in a separate interpreter with
a minimal environment (no inherited tokens) and a best-effort socket guard. That is **not** a
security sandbox: only run SDK versions you would `pip install` yourself. Details:
[docs/threat-model.md](docs/threat-model.md).

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Integration tests build real venvs on first run (about a minute), then reuse them.

## Team web app

`apps/api` (FastAPI, SQLAlchemy, Alembic) and `apps/web` (Next.js) add accounts (email
verification, password reset), organizations with roles and email invitations, projects, runner
tokens, uploaded run history, a compatibility matrix, a finding explorer, release history,
notifications, expiring share links, an approval-based exception registry, plan and usage pages,
data export and deletion, retention, and an audit log. SDK code still runs only on your runners.
Self-host with `docker compose up` ([docs/self-hosting.md](docs/self-hosting.md),
[docs/operations.md](docs/operations.md)). Start here:
[docs/local-development.md](docs/local-development.md); deployment notes:
[docs/self-hosting.md](docs/self-hosting.md).

## Validation experiment

[docs/validation](docs/validation/README.md): the 14-day plan with stop criteria, public evidence,
the interview guide, outreach templates, a five-minute demo and a pilot offer. The real-package
benchmark (`benchmarks/real-packages`) shows breaks a schema diff cannot see.

## Case study

[qdrant-client against Qdrant server 1.20](docs/case-studies/qdrant.md): three real client releases,
real server spec change, findings verified by hand, limits stated.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

## Layout

```
apps/api/             control plane API (import name: codevow_api)
apps/web/             web app and public site (Next.js)
packages/engine/      the engine library and CLI (import name: codevow)
examples/payment-api/ contracts, two SDK versions, adapter, config
benchmarks/           seeded-defect scenarios, benchmark SDK, manifest
tests/unit, tests/integration
docs/                 architecture, threat model, ADRs, progress and backlog
```
