# Threat model (Phase 1: local engine)

Scope: the engine running on a developer machine or in the developer's own CI, executing SDK
versions and an adapter that the developer chose.

## Assets
- Developer machine and CI secrets (env vars, tokens, SSH keys).
- Contract files and response fixtures (may contain customer-shaped data).
- Integrity of verdicts (a wrong "safe" is the worst product failure).

## Trust levels
| Input | Trust | Handling |
|---|---|---|
| `codevow.yaml` | Operator-trusted | Validated; sources must be in `approved_sources`. |
| Contract files | Untrusted data | `yaml.safe_load`, 5 MiB cap, local-only `$ref`, cycle/depth/node limits. Remote refs rejected. |
| SDK packages | Operator-approved, potentially hostile | Run only in a separate interpreter, never in the engine process. |
| Adapter | Operator-written code | Same as SDK. |
| Worker output | Untrusted data | Parsed as JSON only; strings escaped in HTML reports. |

## Threats and mitigations
| Threat | Mitigation (Phase 1) | Gap / planned |
|---|---|---|
| SDK/adapter steals secrets from environment | Worker gets a minimal env (PATH, SYSTEMROOT, TEMP only). | Code can still read files the user can read. Container runner planned. |
| SDK/adapter calls the network | Socket guard in worker blocks `connect`/`getaddrinfo`. | Best effort: native code or `ctypes` can bypass. OS-level network deny planned (container `--network none`). |
| Install scripts run arbitrary code | Only sources the operator approved; install happens in the target venv. | Same as `pip install` itself. Hash-pinned installs planned. |
| SSRF via `$ref` | Only `#/...` refs resolved; anything else is a `ContractError`. | — |
| YAML/ref bombs | Size cap, node budget, depth limit, cycle detection. | — |
| Stored XSS in report | Every value passes through `html.escape`; no inline script. | — |
| Hung or runaway SDK | Per-case timeout kills the worker; reported as inconclusive. | Memory/CPU limits need the container runner. |
| Dependency confusion | Local sources by path; PyPI pins must be exact (`==`). | Private index support planned. |
| Wrong verdict from flaky SDK | Failures repeated `repeat_failures` times; unstable → `flaky`. | — |

## Explicit non-goals for Phase 1
- Running untrusted third-party code from strangers. There is no hosted execution.
- Multi-tenant isolation. There is no server yet.

Do not market the runner as a sandbox.
