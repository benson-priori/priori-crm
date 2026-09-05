# ADR-0014: Database recovery by per-database logical dumps on a co-tenanted cluster

- **Status:** Accepted
- **Date:** 2026-08-21
- **Deciders:** Engineering
- **Supersedes:** [ADR-0013](0013-pitr-continuous-wal-archiving-pgbackrest.md) (Rejected)
- **Related:** ADR-0007 (reliability & backups), issue #70,
  `docs/runbooks/database-backup-restore.md`, `docs/operations/slos.md` (SLO 4),
  `deploy/db_backup.sh`, `deploy/uploads_sync.sh`

## Context

ADR-0013 proposed continuous WAL archiving with pgBackRest to move the RPO
from 24 hours to ~5 minutes. A survey of the live production droplet on
2026-08-21 invalidated its premise.

`164.90.218.101` runs **two production applications**. Business Central's
`priori_prod` and the Sacco application's `genesis_sacco_prod` share one
PostgreSQL 16 cluster. This is permanent: both applications stay on this
droplet, production-only, no staging tier.

WAL archiving and PITR operate on a cluster. `archive_mode` is a cluster
setting, the WAL is one interleaved stream for every database in the data
directory, and `--target-time` rewinds all of them together. Recovering
`priori_prod` to a point in time would silently roll `genesis_sacco_prod` back
to the same instant — destroying writes belonging to a different application,
with no signal to the operator doing the recovery.

So the question is not "how do we get a 5-minute RPO" but "what is the best
recovery posture available on a shared cluster we do not want to split".

## Decision

**Recovery is by per-database logical dump.** `deploy/db_backup.sh` remains
the primary and only database recovery tier. It is `pg_dump -Fc` against a
single database through its connection URL, age-encrypted client-side and
copied offsite — already correctly scoped, and unaffected by co-tenancy
because it never touches the cluster as a whole.

We accept the consequence plainly: **RPO is bounded at ~24 hours for database
state.** That is a real reduction against ADR-0013's proposal, and it is the
honest ceiling for a shared cluster. Uploads keep their hourly offsite mirror
(`deploy/uploads_sync.sh`), so document loss stays bounded at ~1 hour.

**pgBackRest, WAL archiving and PITR are not deployed.** The templates
(`deploy/pgbackrest.conf.template`,
`deploy/postgresql-archiving.conf.template`) and the cron file
(`deploy/cron.d/priori-pgbackrest.cron`) stay in the repository, unused and
marked as such, so the work is recoverable if the applications are ever
separated. Nothing installs them; `deploy/droplet_rebuild.sh` does not enable
archiving.

Rejected alternatives:

| Option | Why not |
|---|---|
| Deploy PITR anyway, document "do not use PITR on Priori" | A recovery path nobody may use during an incident is not a recovery path. It also costs storage and a live `archive_command` on a shared write path. |
| Split the two applications onto separate droplets | The right long-term answer and the reason to revisit this — but it is a cost and ops decision, not one an ADR can make unilaterally. |
| Logical replication of `priori_prod` to a standby | Per-database and would cut the RPO, but adds a second host to operate and does not protect against logical errors (a bad migration replicates faithfully). Reconsider alongside the split. |
| More frequent `pg_dump` | Halving the RPO doubles the load on a 1 vCPU / 2 GB box shared with another production application. Buys little, costs the thing most likely to be scarce. |

## What it does today

- Nightly `deploy/db_backup.sh`: `pg_dump -Fc priori_prod`, age-encrypted,
  copied offsite to Spaces, with retention.
- Hourly `deploy/uploads_sync.sh`: offsite mirror of `shared/uploads`.
- Monthly `scheduled:db-restore-verify`: restores the newest offsite dump into
  a scratch PostgreSQL and checks the migration stamp, table counts,
  `audit_events` freshness, referential spot-checks and index validity.
- Quarterly timed DR drill against a throwaway droplet.

`deploy/droplet_rebuild.sh` refuses to run on a host that is not empty, which
on this droplet is what stops a rebuild from destroying the Sacco application.

## Business logic & rules

- **Never run PITR or `pgbackrest restore` against this cluster.** It is not
  a Priori-scoped operation. If the physical tier is ever revived, it is
  revived only after the applications are separated.
- Recovery of Priori data is always: restore the newest dump into a scratch
  database, verify, then move the required rows or promote the restored
  database. The runbook's surgical row-extraction procedure is the normal
  path for partial loss.
- The Sacco application's data is out of scope for every procedure in this
  repository. We do not back it up, restore it, or reason about its RPO.
  Whoever owns it needs their own posture on the same cluster.

## Consequences

- Database RPO is ~24 h, uploads RPO ~1 h, RTO ≤ 4 h. SLO 4 states these
  directly rather than a WAL-derived figure.
- The backup-freshness dead-man's switch loses its WAL check; what remains is
  dump freshness (> 26 h), uploads archive (> 26 h), and the hourly-sync
  heartbeat (> 120 min).
- A bad migration or an erroneous bulk update is recoverable only to the
  previous night. This is the sharpest edge of the decision and the strongest
  argument for separating the applications.
- One fewer moving part: no repo cipher passphrase to escrow, no
  `archive_command` on a shared write path that could stall commits for both
  applications if the offsite target became unreachable.

## Improvements

1. **Separate the applications onto their own droplets.** This is the
   unblocker. Once `priori_prod` has a cluster to itself, ADR-0013 becomes
   viable as written and the ~5-minute RPO is back on the table.
2. Until then, consider a pre-migration dump in `production_release.sh` —
   it already takes one, which is what bounds migration risk to the release
   itself rather than to the nightly cadence.
3. Revisit logical replication if a second host appears for any other reason.

## Resilience & <1s response rules

No request-path impact. Removing the `archive_command` in fact removes a
failure mode from the write path: with archiving enabled and the offsite
target unreachable, PostgreSQL retains WAL until `pg_wal` fills, at which
point **both** applications stop accepting writes. Logical dumps run out of
band and cannot stall a commit.
