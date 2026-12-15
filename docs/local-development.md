# Local development: API and web app

Requires Python 3.11+ and Node.js 20.9+.

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install -e "packages/engine[dev]" -e "apps/api[dev]"
.venv\Scripts\codevow-api migrate          # creates ./codevow-dev.db (SQLite)
.venv\Scripts\codevow-api serve            # http://127.0.0.1:8000, docs at /api/docs
```

```powershell
cd apps/web
npm ci
npm run dev                                 # http://localhost:3000, proxies /api to :8000
```

The web app talks only to its own origin; `next.config.ts` proxies `/api/*` to `CODEVOW_API_URL`
(default `http://127.0.0.1:8000`), so session cookies stay first-party and no CORS is needed.

## Try the whole flow

1. Sign up at http://localhost:3000/signup, create an organization and a project (`payments`).
2. Under Runners, create a runner and copy its token.
3. Upload a real run:

```powershell
.venv\Scripts\codevow run examples/payment-api/codevow.yaml --out run1
$env:CODEVOW_TOKEN = "cvr_..."
.venv\Scripts\codevow upload run1 --server http://localhost:3000 --project payments --release v1.0.0
```

Emails (verification, reset, invitations) are printed to the API log with the default `console`
backend; copy links from there.

Dev-only demo account used while building this: `owner@demo.test` / `local-demo-passphrase-2026`
(it exists only in a local `codevow-dev.db`; delete the file to reset).

## Tests

```powershell
.venv\Scripts\python -m pytest -q              # engine, CLI, API (SQLite)
cd apps/web; npm run typecheck; npm run build
```

CI also runs `tests/api` against PostgreSQL 17 (`CODEVOW_TEST_DATABASE_URL`).
