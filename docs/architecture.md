# Codevow architecture

Status: Phase 4. The engine sections below are unchanged since Phase 1; the control plane is described
at the end. This document describes what exists, and marks what is planned.

## Shape

Codevow is a **modular monolith, local-first**. The compatibility engine is a plain Python
library (`packages/engine`, import name `codevow`) with no web framework dependency. The CLI,
CI integration and hosted control plane (planned) are thin layers on top of it.

```
                 ┌──────────────────────── control plane (planned, Phase 4) ─┐
                 │ FastAPI + Postgres: orgs, projects, result ingestion       │
                 └───────────────▲───────────────────────────────────────────┘
                                 │ upload of redacted results (opt-in, planned)
┌────────────────────────────────┴──────────────── execution plane (Phase 1) ┐
│ developer laptop or customer CI                                           │
│                                                                            │
│  codevow.yaml ──► config ──► contracts ──► generate ──► execution ──► diff │
│                    │          (OpenAPI/     (seeded,     (one worker   (classify,
│                    │           JSON Schema)  validated)   process per   minimize,
│                    │                                      SDK venv)     regress)
│                    └──► environments (venv per SDK version, cached) ─┘      │
│                                                         report.html / results.json
└────────────────────────────────────────────────────────────────────────────┘
```

## Modules (`packages/engine/src/codevow/`)

| Module | Responsibility |
|---|---|
| `contracts.py` | Load OpenAPI 3.0 / 3.1 / JSON Schema; local-only `$ref` resolution with cycle, depth and node limits; OpenAPI 3.0 → JSON Schema 2020-12 normalization; report constructs the generator does not target. |
| `generate.py` | Deterministic schema-aware case generation: boundary values per type, one-factor-at-a-time variation, then seeded random combinations. Every case is validated with `jsonschema` before use. Records coverage tags. |
| `environments.py` | One virtual environment per SDK version, keyed by source hash + runtime. Records `pip freeze`, artifact hash, install status. Install failure = environment failure, never a regression. |
| `worker.py` | Stdlib-only script that runs **inside** each SDK venv. Loads the adapter, decodes mock responses, returns observations as JSON lines. Never imported by the engine. |
| `execution.py` | Starts/stops workers, per-case timeouts, minimal environment variables, best-effort network denial. |
| `diff.py` | Builds the matrix (SDK version × case), groups failures by signature, classifies findings, repeats failures to check reproducibility, derives the release recommendation. |
| `minimize.py` | Delta-debugging-style reduction that keeps the case schema-valid and the failure signature identical. |
| `regression.py` | Emits a self-contained pytest file per finding and verifies it reproduces in the failing env and passes in a passing env. |
| `report.py` | Self-contained HTML report (all values escaped) + `results.json`. |
| `engine.py` | Orchestrates one run from a config file. |
| `__main__.py` | Minimal `python -m codevow run` entry point until the Typer CLI lands (Phase 2). |

## Data flow of one run

1. Load `codevow.yaml`; check every SDK source kind is listed in `execution.approved_sources`.
2. Parse baseline and candidate contracts, extract the response schema of the selected operation.
3. Generate cases from both schemas; label each case `valid_under: {baseline, candidate}`. Cases
   valid under neither are discarded (robustness mode is planned, and will be reported separately).
4. Prepare one venv per SDK version (cached).
5. Run every case through every SDK version via its worker.
6. Group failures by `(sdk_version, failure_signature)`, repeat the representative to confirm
   reproducibility, classify.
7. Minimize each regression, re-execute the reduced case against all versions.
8. Generate and verify a regression test per finding.
9. Write `results.json` and `report.html` to `.codevow/runs/<run-id>/`.

## Trust boundary

The engine process never imports SDK or adapter code. That code runs in a separate interpreter
started with `-I`, a minimal environment (no inherited secrets), a temporary working directory
and a socket guard. **This is dependency isolation, not a security sandbox**: see
[threat-model.md](threat-model.md).

## Control plane (Phase 4)

```
browser ──► apps/web (Next.js, :3000) ──/api proxy──► apps/api (FastAPI, :8000) ──► SQLite / PostgreSQL
runner (codevow upload, Bearer cvr_…) ──────────────────────────┘
```

- The browser talks only to the web origin; the API is proxied, so cookies are first-party.
- Cookie sessions for people (CSRF token + Origin check on writes), hashed bearer tokens for runners.
- Every organization-scoped query filters on `org_id` obtained from the caller's membership.
- Uploaded results are stored as validated JSON plus extracted finding rows for history queries.

## Evolution

- Typer CLI, config validation, replay (Phase 2); GitHub Action + policy engine (Phase 3);
  FastAPI control plane + Next.js app (Phase 4). Directories for those are created when the work
  starts, not before.
- Containerized runner (non-root, no network, resource limits) before any execution of code that
  the operator did not choose themselves.
