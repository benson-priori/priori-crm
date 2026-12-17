#!/usr/bin/env bash
# Dump the staging database, ON the MochaHost cPanel account.
#
# Piped over ssh by .github/workflows/deploy-staging.yml *before* anything is
# shipped, so a failure here leaves staging exactly as it was. Restore steps:
# docs/operations/deployment.md §4.8.

set -euo pipefail

APP_DIR="${APP_DIR:-$HOME/apps/priori-api}"
VENV_ACTIVATE="${VENV_ACTIVATE:-$HOME/virtualenv/apps/priori-api/3.12/bin/activate}"
# Outside the app and the docroot: rsync --delete and the web never reach it.
BACKUP_DIR="${BACKUP_DIR:-$HOME/backups/priori-crm-staging}"
KEEP=5

log() { printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*"; }

[ -f "$VENV_ACTIVATE" ] || { log "FATAL: no venv at $VENV_ACTIVATE"; exit 1; }
[ -f "$APP_DIR/.env" ] || { log "FATAL: $APP_DIR/.env is missing"; exit 1; }
command -v pg_dump >/dev/null || { log "FATAL: pg_dump not found on this host"; exit 1; }

# shellcheck disable=SC1090
source "$VENV_ACTIVATE"

# Customer data: readable by this account only, from the first byte.
umask 077
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
BACKUP="$BACKUP_DIR/pre-deploy-$(date -u '+%Y%m%d%H%M%S').dump"

log "Backing up to $BACKUP"
# The connection goes through the environment: arguments show in `ps`. Tenant
# tables force row-level security (ADR-0015), hence the bypass setting.
ENV_FILE="$APP_DIR/.env" python - > "$BACKUP" <<'PY' || {
import os

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

url = make_url(dotenv_values(os.environ["ENV_FILE"])["DATABASE_URL"])
connection = {
    "PGHOST": url.host,
    "PGPORT": url.port,
    "PGUSER": url.username,
    "PGPASSWORD": url.password,
    "PGDATABASE": url.database,
    "PGOPTIONS": "-c app.rls_bypass=on",
}
os.environ.update({name: str(value) for name, value in connection.items() if value})
os.execvp("pg_dump", ["pg_dump", "-Fc", "--enable-row-security"])
PY
  rc=$?
  rm -f "$BACKUP"
  log "FATAL: the backup failed (exit $rc); nothing was deployed"
  exit "$rc"
}
pg_restore --list "$BACKUP" >/dev/null || { log "FATAL: the backup cannot be read"; exit 1; }
log "Backup done: $(du -h "$BACKUP" | cut -f1)"

# shellcheck disable=SC2012 # names are pre-deploy-<timestamp>.dump
ls -1t "$BACKUP_DIR"/pre-deploy-*.dump | tail -n "+$((KEEP + 1))" | xargs -r rm -f --
