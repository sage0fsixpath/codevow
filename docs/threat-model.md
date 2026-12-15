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

## Phase 4 addition: control plane (API + web app)

| Threat | Mitigation | Gap / planned |
|---|---|---|
| Cross-tenant read/write | Every org route resolves the org through the caller's membership; other orgs answer 404; runner uploads resolve projects inside the runner's org only. Tested in `tests/api`. | Database-level row security (Postgres RLS) not used yet. |
| Privilege escalation | Role → permission map enforced server-side; only owners touch the owner role; last owner cannot leave or step down. | Fine-grained permissions planned. |
| Session theft / CSRF | HttpOnly SameSite=Lax cookie, Secure behind HTTPS, per-session CSRF header, Origin allow-list on writes, revocable sessions. | — |
| Credential stuffing | scrypt hashes, uniform timing for unknown users, 10 failures / 15 min per email+IP. | Limiter is per process. No MFA yet. |
| Runner token leak | Shown once, stored as SHA-256, optional project scope, revocation, CLI reads it from env and refuses plain HTTP to remote hosts. | No automatic rotation or expiry yet. |
| Malicious uploads | Pydantic schema validation, 10 MiB cap, finding id/classification enums, idempotency by run id + checksum. | Per-org storage quotas planned. |
| Stored XSS from SDK messages | React renders text only; no `dangerouslySetInnerHTML` on data; CSP with `default-src 'self'`. | CSP still allows inline scripts (Next bootstrap); nonce-based CSP planned. |
| Sensitive fixtures leaving the runner | Upload sends only finding evidence by default; messages redacted by the engine before upload. | Per-field redaction rules planned. |

## Phase 5 addition

| Threat | Mitigation | Gap / planned |
|---|---|---|
| Account takeover via reset | Reset tokens: random, hashed, 1 hour, single use; reset revokes every session; same response for unknown emails. | No MFA yet. |
| Invitation hijack | Invitation must be accepted by a signed-in account whose email equals the invited address. | — |
| Leaked share link | Expiry (max 90 days), revocation, view count, no-referrer, noindex; content has no runner paths. | Anyone holding a live link can read the report, by design. |
| Self-approved waivers | Exceptions need a different admin/owner to approve; max 180 days; all actions audited. | — |
| Forged billing events | HMAC-SHA256 over timestamp and body, 5-minute window, event ids stored once. Disabled without a secret. | Provider adapters not written yet. |
| Metrics leaking routes/volume | `/metrics` returns 404 unless a bearer token is configured. | — |
| Personal data in uploads | CLI strips file paths (incl. tracebacks); server strips them again for shared views. | Free-text messages may still contain data the SDK put there. |
