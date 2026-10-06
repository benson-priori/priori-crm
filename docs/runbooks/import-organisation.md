# Runbook: import another deployment as an organisation (Veripay)

Audience: the operator with database and file access. Related: ADR-0015,
`api/scripts/import_organisation.py` (its docstring is the reference).

Veripay runs as a second deployment with its own database. This moves it into
the shared database as a new organisation.

## Before

- Take a fresh backup of the target database (`database-backup-restore.md`).
- Have a dump of the source (Veripay) database and enough disk for a scratch copy.
- Run from the `api/` directory with the target `DATABASE_URL` set to a role
  that can write every table (the migration/owner role; see `rls-database-roles.md`).

## Steps

1. Restore the source dump into a scratch database and migrate it to this
   deployment's Alembic head:

   ```shell
   DATABASE_URL=postgresql://.../veripay_import alembic upgrade head
   ```

   The tenancy migration assigns all its records to its first organisation.
2. Dry run (everything is executed and counted, then rolled back):

   ```shell
   python -m scripts.import_organisation \
       --source postgresql://user:pass@host/veripay_import \
       --slug veripay --manifest veripay-import.json --dry-run
   ```

   Options: `--name` (default: source name), `--source-organisation <uuid>`
   (when the source holds several), `--target` (default `DATABASE_URL`).
3. Read the counts, then run again without `--dry-run`. It runs in one
   transaction on the target.
4. Copy the source uploads directory (or bucket) into this deployment's without
   overwriting. Storage keys are copied unchanged and do not collide.
5. Check: the manifest (`"multi_tenant": true`, source and new organisation ids,
   revision, row counts); `GET /platform/owners` lists the organisation; sign in as
   a Veripay user (`?org=veripay` or the choice step) and open an old invoice and PDF.
6. Invite or confirm the admin if needed (`create-organisation.md` for the
   console steps); then point Veripay's domain at this deployment and retire the
   old one after the agreed hold period.

## What the script does

- Creates the organisation (new id, given slug) from the source profile.
- People are matched by email: an existing account here keeps its password and
  preferences and gains a membership with its source role; others are copied with
  their password. Platform operators are not copied.
- Copies business records, settings and history, module entitlements, audit
  events and the email outbox, re-pointing organisation and people.
- Continues each numbering sequence where the source left it.
- Does not copy OTP codes or password reset tokens (they expire).

## If it fails

Nothing is committed on failure (single transaction); fix the cause and rerun.
A slug already in use is refused. Never rerun a committed import into the same
slug; to redo it, restore the backup taken in "Before".
