# Runbook: row-level security and the database roles

Audience: whoever provisions the database. Related: ADR-0015,
`database-backup-restore.md`.

## What the code does

Every tenant table has `ENABLE` and `FORCE ROW LEVEL SECURITY` and a policy
`organisation_isolation` comparing `owner_profile_id` with the
transaction-local setting `app.current_org` (or `app.rls_bypass = 'on'`).
The application sets both at the start of every transaction.

A policy does not bind a role that is a superuser or has `BYPASSRLS`. `FORCE`
makes it bind the table owner too. So RLS is only a backstop when the role the
application connects as is neither of those.

## Recommended split

| Role | Used for | Attributes |
| --- | --- | --- |
| migration role (owner of the tables) | `alembic upgrade head`, the import script, restores | owns the schema; not a superuser |
| app role | the running API and the scheduled jobs | `NOSUPERUSER NOBYPASSRLS`; `SELECT, INSERT, UPDATE, DELETE` on tables, `USAGE` on sequences; no DDL |

Example (adapt names and passwords):

```sql
CREATE ROLE app_runtime LOGIN PASSWORD '<secret>' NOSUPERUSER NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO app_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE <migration_role> IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_runtime;
```

Where the code differs from the earlier plan: the application has no separate
"migration URL" setting. Both the API and `alembic/env.py` read `DATABASE_URL`.
Run the migration with `DATABASE_URL` set to the migration role for that
command, and run the API with `DATABASE_URL` set to the app role. If both use
the same owner role, `FORCE` still applies to the owner, but a superuser
would skip the policies entirely.

## Verify

`GET /api/v1/health/detailed` returns `row_security`:

```json
{"enforced": true, "reason": null, "role": "app_runtime", "tables": 22}
```

`enforced` is false with a `reason` when the role is a superuser or has
`BYPASSRLS`, or when a tenant table lacks the policy or `FORCE`. Treat false
in production as a configuration fault. Direct check:

```sql
SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;
```

## Limits

The policy trusts the setting the application sends. It stops forgotten
filters and raw SQL that does not set it; it does not stop code that sets
`app.rls_bypass` itself. Do not give the app role to anything else.
