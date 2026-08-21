# Service Level Objectives (SLOs)

SLOs define what *good* looks like **before** something breaks. They turn
vague expectations (“the API should be fast and reliable”) into measurable
commitments — and we must know the system is breaking **before the
customers do** (see the synthetic monitoring section below).

## Availability reference table

| Target | Allowed downtime / year | / 30-day month |
|---|---|---|
| 99% | 3.65 days | ≈ 7.3 hours |
| 99.9% | 8.77 hours | ≈ 43.8 minutes |
| 99.99% | 52.59 minutes | ≈ 4.4 minutes |

## Our SLOs

### 1. API availability — **99.9%** (monthly window)
- **SLI**: share of successful synthetic probes against
  `GET /api/v1/health` (200 + `"status":"healthy"` within the latency
  budget).
- **Measured by**: `scheduled:synthetic-critical-path` (every 5 minutes,
  `.gitlab/ci/scheduled-jobs.yml`). ≤ 8 failed probes per 30-day month
  keeps the SLO.
- **Error budget**: ≈ 43.8 minutes of downtime per month.

### 2. API latency — **95% of requests < 500 ms** (monthly window)
- **SLI**: `duration_ms` from the structured request logs
  (`RequestLoggingMiddleware`); the same value is returned to clients as
  `X-Response-Time`.
- Synthetic probes enforce a hard 5 s budget on the critical path.

### 3. Email delivery — **zero dead-lettered emails; queued mail delivered within 15 minutes**
- **SLI**: the drain summary (`delivered` / `failed` / `dead`) reported by
  `POST /api/v1/internal/email-outbox/drain` on the ~5-minute schedule.
- Any `dead > 0` fails the scheduled job immediately (alert). See
  `email-outbox-dlq.md`.

### 4. Data durability — **RPO ≤ 24 h (database), ≤ 1 h (uploads), RTO ≤ 4 h**
- **RPO** (max data loss) — database: **≤ 24 hours**, bounded by the nightly
  `pg_dump` (`deploy/db_backup.sh`, age-encrypted client-side with its own
  escrowed key, copied offsite). This is the only database recovery tier.
- **RPO** — uploads: **≤ 1 hour**, via the hourly offsite mirror
  (`deploy/uploads_sync.sh`).
- **RTO**: ≤ 4 hours from total droplet loss to serving again, following the
  runbook; rehearsed by a quarterly timed DR drill.

> **Why not the 5-minute RPO that ADR-0013 proposed.** The production droplet
> runs two applications: `priori_prod` and the Sacco application's
> `genesis_sacco_prod` share one PostgreSQL cluster. WAL archiving and PITR
> are cluster-scoped — `--target-time` would rewind *both* databases together,
> so recovering this application would silently destroy another one's data.
> ADR-0013 is **Rejected**; [ADR-0014](../adr/0014-logical-dump-recovery-on-a-co-tenanted-cluster.md)
> records the accepted posture. Separating the applications onto their own
> clusters is what would put the 5-minute RPO back on the table.
>
> The sharp edge to be aware of: a bad migration or an erroneous bulk update
> is recoverable only to the previous night. `production_release.sh` takes a
> pre-migration dump, which bounds *release* risk to the release itself — but
> nothing bounds an in-day operator error more tightly than 24 hours.

- **SLIs**:
  - `scheduled:backup-freshness` (dead-man's switch) fails red if the nightly
    dump (> 26 h), uploads archive (> 26 h), or hourly-sync heartbeat
    (> 120 min) is stale. These run **daily**, so worst-case detection
    latency is **~1 day**;
  - the monthly `scheduled:db-restore-verify` run restores the newest
    offsite dump into a scratch Postgres and verifies the migration stamp,
    key table counts, `audit_events` freshness, referential spot-checks, and
    index validity. Its `RPO_HOURS=26` reflects the nightly cadence (24 h +
    scheduling slack). A red run is the alert, in both cases.
- Procedures and infrastructure checklist:
  [`../runbooks/database-backup-restore.md`](../runbooks/database-backup-restore.md).

## Error-budget policy

- Budget intact → normal feature velocity.
- Budget > 50% burned mid-window → reliability work is prioritised in
  planning; risky deploys need explicit sign-off.
- Budget exhausted → feature freeze on the affected service until the
  window resets; only reliability fixes ship.

## Synthetic monitoring

The critical path runs **every 5 minutes** via a GitLab pipeline schedule
(`SCHEDULED_TASK=synthetic`, cron `*/5 * * * *`):

1. `GET /api/v1/health` — expect 200 + `"status":"healthy"`.
2. `GET /api/v1/ping` — expect 200 + `"ping":"pong"`.
3. Frontend root (when `FRONTEND_BASE_URL` is configured) — expect 2xx.

Any non-2xx, unexpected body, or response slower than
`SYNTHETIC_MAX_SECONDS` (default 5 s) fails the job and turns the
scheduled pipeline red. Configure pipeline-failure notifications on that
schedule so a red run pages on-call — that is the alerting channel until
native metrics/alerts land (issue #4).
