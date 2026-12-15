# Codevow

**Know what breaks before you ship.**

Codevow runs your real SDK versions against schema-valid API responses, finds the versions that
disagree, shrinks each failure to a small reproducer and writes a regression test for it.
Verdicts come from observed execution, not from predictions.

> Status: **Phase 2, alpha.** The local engine and `codevow` CLI work end to end for Python SDKs and
> OpenAPI/JSON Schema response contracts. There is no CI integration or web app yet: see
> [docs/PROGRESS.md](docs/PROGRESS.md) and [docs/feature-maturity.md](docs/feature-maturity.md).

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
| `codevow run CONFIG [--json] [--quiet] [--out DIR]` | Full run: generate, execute, classify, reduce, report |
| `codevow replay RUN_DIR [--config CONFIG]` | Re-execute a stored run's cases and reduced responses (e.g. after a fix); reports resolved / persisting / new findings |
| `codevow report RUN_DIR` | Re-render `report.html` from `results.json` |
| `codevow export RUN_DIR [-f junit\|markdown\|sarif\|all]` | JUnit XML for CI, Markdown for PR comments, SARIF for code scanning |
| `codevow benchmark [MANIFEST]` | Run the seeded-defect benchmark ([benchmarks/README.md](benchmarks/README.md)) |
| `codevow version` | Print the version |

`--json` writes a machine-readable summary to stdout and progress to stderr. Config files are
strict: unknown keys are rejected so typos do not silently change a run. Error messages, tracebacks
and install logs are redacted for common secret formats before anything is written
(`redaction: false` turns this off); response bodies are evidence and are never altered.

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

## Layout

```
packages/engine/      the engine library (import name: codevow)
examples/payment-api/ contracts, two SDK versions, adapter, config
benchmarks/           seeded-defect scenarios, benchmark SDK, manifest
tests/unit, tests/integration
docs/                 architecture, threat model, ADRs, progress and backlog
```
