# ADR 0002: One long-lived worker process per SDK environment, JSON lines over stdio

Date: 2026-12-15. Status: accepted.

## Context
Each SDK version needs its own interpreter (conflicting dependencies). Minimization needs
hundreds of small executions, so a process per case is too slow.

## Decision
- `worker.py` is stdlib-only and is executed (not imported) by the venv's interpreter with `-I`.
- Protocol: first line = init (adapter path, package, expected version, config); then one JSON
  request per line, one JSON response per line. Adapter `print()` output is redirected to stderr
  so it cannot corrupt the protocol.
- The worker reports the installed package version; a mismatch with the configured version is an
  environment failure.
- Timeout: the engine kills and restarts the worker; the case is `inconclusive`.

## Consequences
- Cheap repeated execution; cache by canonical JSON of the response.
- State can leak between cases inside one worker (an SDK with global caches). Adapters must create
  fresh clients per call; documented in the adapter guide.
