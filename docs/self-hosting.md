# Self-hosting the control plane (alpha)

Nothing here has been deployed by the Codevow project yet; this is the intended setup, tested in CI
against PostgreSQL 17 but not in a production environment.

## Pieces
- **API**: `codevow-api serve` (FastAPI + Uvicorn). Stateless except for an in-process failed-login
  limiter (run one API process, or move the limiter to the database before scaling out).
- **Database**: PostgreSQL. Install the driver with `pip install "apps/api[postgres]"`.
- **Web**: `npm run build && npm run start` in `apps/web`, with `CODEVOW_API_URL` pointing at the API.
- **Runners**: your own machines or CI. The server never executes customer SDK code.

## Configuration (API)
| Variable | Meaning |
|---|---|
| `CODEVOW_DATABASE_URL` | e.g. `postgresql+psycopg://codevow:...@db:5432/codevow` |
| `CODEVOW_COOKIE_SECURE` | `true` behind HTTPS (also turns on HSTS) |
| `CODEVOW_ALLOWED_ORIGINS` | comma-separated web origins allowed to make signed-in changes, e.g. `https://codevow.example.com` |

Apply migrations before each deploy: `codevow-api migrate`. Expose only the web app publicly; keep
the API reachable from the web server (and from runners, through the web app's `/api` proxy).

## Before calling it production
- HTTPS everywhere; runners refuse to send tokens over plain HTTP to non-local hosts.
- Database backups with a tested restore (not yet documented with real numbers).
- Email delivery for verification and password reset does not exist yet.
- No rate limiting beyond failed logins yet; put the app behind a proxy that limits request rates.
