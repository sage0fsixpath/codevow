# Self-hosting the control plane (alpha)

Nothing here has been deployed by the Codevow project yet. The Docker Compose stack below is built,
started and smoke-tested in CI; it has not run in production.

## Quick start
```sh
cp .env.example .env        # set POSTGRES_PASSWORD; for HTTPS also CODEVOW_COOKIE_SECURE=true
docker compose up -d --build
```
The web app listens on port 3000 and proxies `/api` to the API container; put an HTTPS reverse
proxy in front of it. Migrations run automatically (the `migrate` service) before the API starts.
Operations, backups and runbooks: [operations.md](operations.md).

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
| `CODEVOW_PUBLIC_URL` | base URL used in email links |
| `CODEVOW_EMAIL_BACKEND` | `console` (logs emails, development only) or `smtp` with `CODEVOW_SMTP_HOST/PORT/USER/PASSWORD/FROM/TLS` |
| `CODEVOW_BILLING_MODE` | `off` (default, no plan limits) or `enforce` |
| `CODEVOW_BILLING_WEBHOOK_SECRET` | enables the signed billing webhook (see below) |
| `CODEVOW_METRICS_TOKEN` | enables `/api/v1/metrics` with this bearer token |
| `CODEVOW_SECRET_KEY` | Fernet key that encrypts identity provider secrets; required for single sign-on ([sso.md](sso.md)) |

Apply migrations before each deploy: `codevow-api migrate`. Expose only the web app publicly; keep
the API reachable from the web server (and from runners, through the web app's `/api` proxy).

## Billing (inactive)
No payment provider is integrated or activated: provider eligibility for the operating company,
taxes and terms must be settled first. `POST /api/v1/billing/webhook` accepts provider-neutral
events signed as `Codevow-Signature: t=<unix>,v1=<hex HMAC-SHA256 of "t.body">` with a 5-minute
replay window, stores each event id once, and updates an organization's plan. A small adapter
per provider translates its events into this format. `codevow-api set-plan ORG PLAN` sets a plan
manually (audited).

## Before calling it production
- HTTPS everywhere; runners refuse to send tokens over plain HTTP to non-local hosts.
- A real SMTP server for verification, reset and invitation emails (the console backend only logs them).
- Backups restored at least once (see operations.md). Recovery objectives are not defined yet.
- No rate limiting beyond failed logins yet; put the app behind a proxy that limits request rates.
- Pin base images by digest for reproducible builds (the Dockerfiles use tags today).
