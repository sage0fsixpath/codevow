# Operations runbook (self-hosted control plane)

Status: written for the Docker Compose stack in `docker-compose.yml`, exercised in CI (build, start,
smoke test). It has not been run in production by the Codevow project. Recovery objectives are not
set yet: decide them when a real hosting setup and its costs are chosen.

## Daily jobs
| Job | Command | Why |
|---|---|---|
| Retention purge | `docker compose exec api codevow-api purge` | Deletes runs past each organization's retention period, expired links and old sessions. Prints counts as JSON. |
| Backup | see below | Database is the only state; runners keep their own artifacts. |

Schedule both with cron or your platform's scheduler, once a day.

## Backups and restore
```sh
# backup (custom format, compressed)
docker compose exec -T db pg_dump -U codevow -d codevow -Fc > codevow-$(date -u +%Y%m%dT%H%MZ).dump
# restore into an empty database
docker compose exec -T db pg_restore -U codevow -d codevow --clean --if-exists < codevow-YYYYMMDDTHHMMZ.dump
```
A backup you have not restored is not a backup: restore one into a scratch stack every month and
open the app. Keep copies off the machine that runs the database.

## Monitoring
- Liveness: `GET /api/v1/health`. Readiness (database reachable): `GET /api/v1/ready` (503 when not).
- Metrics: set `CODEVOW_METRICS_TOKEN`, scrape `GET /api/v1/metrics` with `Authorization: Bearer <token>`
  (Prometheus text format: request counts by route and status class, latency sums).
- Logs: one JSON line per request with `request_id`; error responses carry the same id, so a user's
  report can be matched to the log line.

Suggested alerts: readiness failing for 2 minutes; 5xx rate above 1% for 10 minutes; no
`run.uploaded` audit events for a day when CI normally uploads; disk on the database volume above 80%.

## Runbooks
**Database unavailable.** `/ready` returns 503, API calls fail with `internal_error`. Check
`docker compose ps db` and `docker compose logs db`. Runners keep their results locally and can
re-upload later (uploads are idempotent by run id), so no data is lost on the runner side.

**Failed migration.** `migrate` exits non-zero and `api` does not start (it depends on it). Read
`docker compose logs migrate`. Restore the pre-deploy backup if the migration partially applied,
roll back the image tag, and fix forward. Always take a backup before deploying a new version.

**Runner uploads failing.** The CLI prints the server's message. 401: token revoked or wrong (create
a new runner). 404: project slug wrong or the runner is scoped to another project. 402: plan limit
(enforce mode only). 409: a different result reused a run id. 413: results over 10 MiB (upload
without `--include-all-cases`).

**Authentication problems.** 429 on sign-in means 10 failures in 15 minutes for that email and IP;
it clears by itself (and on API restart). Users can reset their password by email; with the console
email backend, reset links appear in the API log, which is only acceptable in development.

**Billing webhook failures (enforce mode).** 400 `invalid_signature`: secret mismatch or clock skew
over 5 minutes. Events are stored by id, so the provider can safely retry. Manual fix:
`codevow-api set-plan ORG PLAN` (audited).

**Excessive resource usage.** Uploads are capped at 10 MiB; no SDK code runs on the server. Large
databases come from long retention: lower it in Settings or on the plan.

**Security incident.** Revoke affected runners (Runners page) and sessions (users can sign out
devices; resetting a password signs out everywhere). Export the audit log (Settings, owners). Rotate
`POSTGRES_PASSWORD`, SMTP and metrics secrets. Follow SECURITY.md for disclosure.
