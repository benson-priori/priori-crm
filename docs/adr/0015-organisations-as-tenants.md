# ADR-0015: Organisations as tenants

- **Status:** Accepted
- **Date:** 2026-10-02
- **Deciders:** Backend + frontend team
- **Related:** ADR-0004 (auth), ADR-0007 (backups), ADR-0011 (platform operator), ADR-0014 (logical dumps), ADR-0016 (organisation settings), `docs/plans/organisation-settings-preferences-switcher.md`, runbooks `create-organisation.md`, `rls-database-roles.md`, `import-organisation.md`, `cors-organisation-header.md`

## Context
Business Central ran one organisation per deployment (the owner profile with
id `00000000-0000-0000-0000-000000000001`). The second customer, Veripay, runs
as a second deployment with its own database. Running each customer as its own
deployment costs a database, a droplet and a release per customer. People
also work for more than one organisation (an accountant, a consultant), and
the first design (one organisation per person) did not allow that.

## Decision
1. **An organisation is an `owner_profiles` row.** It has a `slug` (unique, used
   in links and `?org=<slug>`) and a `status` (`active` or `suspended`). All
   business data lives in one database, one deployment.
2. **`TenantScoped` and stamping.** The business tables mix in `TenantScoped`
   (`api/app/common/tenancy.py`), which adds `owner_profile_id` (NOT NULL,
   indexed, foreign key). `audit_events` and `email_outbox` use
   `OrganisationStamped`: the same column, nullable, stamped when an
   organisation is in scope and filtered explicitly by their readers.
3. **ORM criteria.** Every ORM `SELECT`, `UPDATE` and `DELETE` on a tenant
   table is filtered with `with_loader_criteria` to the organisation in scope;
   new rows are stamped on flush; writing a row into another organisation, or
   touching a tenant table with no organisation in scope, raises
   `TenancyError` (the API answers 403 `NO_ORGANISATION`). Nothing falls back to
   an organisation in production; only the test suite sets a fallback.
4. **PostgreSQL row-level security.** Each tenant table has `ENABLE` and
   `FORCE ROW LEVEL SECURITY` and one policy, `organisation_isolation`: a row is
   visible and writable when `owner_profile_id = current_setting('app.current_org')`
   or `app.rls_bypass = 'on'`. Both settings are transaction-local, set from
   the session's organisation at the start of every transaction. It is a
   backstop for raw SQL and forgotten filters, not a defence against code
   that sets `app.rls_bypass` itself. `/health/detailed` reports
   `row_security.enforced`.
5. **Bypass is explicit.** `tenancy.bypass()` switches both layers off for work
   that spans organisations: the platform console, the scheduler (which then
   loops over active organisations, each inside `organisation_scope`),
   migrations and the import script.
6. **Many-to-many memberships, a role per organisation.**
   `organisation_memberships (owner_profile_id, user_id, role, status)` with
   role `admin|manager|member` and status `invited|active|deactivated`. Every
   role check reads the membership of the organisation the request acts in;
   `users.role` only identifies the platform operator. Customer and vendor
   emails are unique per organisation. Document numbers, billing-profile codes
   and sequences are per organisation (`reference_sequences` keys are
   `<org id>:<key>`).
7. **The token's `org` claim is the authority.** `get_current_user` requires an
   active membership of an active organisation (403 `ORGANISATION_UNAVAILABLE`
   otherwise). A tab sends `X-Organisation-Id`; a mismatch with the token is
   409 `ORGANISATION_MISMATCH`, so a stale tab cannot write into the wrong
   organisation.
8. **Sign-in choice step and switcher.** `POST /auth/verify-otp` returns tokens
   for the organisation named (`organisation` slug / `?org=`), the person's
   only organisation, or their saved default. With several and no default it
   returns a one-use `choice_token` (ten minutes) and the options; the client
   spends it at `POST /auth/select-organisation` (`make_default` saves the
   default). `POST /auth/switch-organisation` spends the refresh token and
   issues a pair for another of the person's organisations, audited; the
   original sign-in time carries over. `GET /me/context` lists the person's
   organisations; the switcher hides when there is one.
9. **Organisations are created by the platform operator**, never by
   self-registration: `POST /platform/owners` creates the organisation and
   invites its first admin (an existing account just gains a membership).
   The operator has no organisation and no access to business records.
10. **Suspension.** `PATCH /platform/owners/{id}` with `status: suspended`
    refuses the organisation's members at their next request (403), drops it
    from switchers and skips it in scheduled jobs; reactivation reverses it.
    Every change is audited (`organisation.suspended`, `organisation.reactivated`).
11. **Files** live under `tenants/<organisation id>/...`. Exports stamp
    `"deployment_boundary": "multi_tenant"` and `owner_profile_id`.
12. **Moving a deployment in** uses `api/scripts/import_organisation.py`.

## What it does today
- `api/app/common/tenancy.py` (scoping, RLS SQL, health status),
  `common/dependencies.py` (`get_current_user`, membership, 409/403),
  `modules/auth/` (sign-in, choice, switch), `modules/members/`,
  `modules/platform/` (create, rename, suspend, audit),
  `alembic/versions/2026_09_28_1200-6c7d8e9f0a1b_organisations_tenancy.py`,
  `api/scripts/import_organisation.py`.
- Tests: `tests/test_organisations.py` (isolation, sign-in, switching, console,
  jobs, import) and `tests/test_tenancy_sweep.py` (every tenant table that can
  be built generically, CORS header, export stamps, operator context).

## Business logic & rules
- No query on a tenant table runs without an organisation or an explicit bypass.
- A person can belong to several organisations with a different role in each;
  deactivation and removal are per organisation; an organisation keeps an
  active admin.
- A platform operator has no organisation: `/me/context` and every business
  endpoint answer 403 `NO_ORGANISATION` for them.
- Downgrading the tenancy migration is refused while more than one organisation exists.

## Consequences
- Positive: one deployment, one release and one backup for all customers; a
  forgotten filter returns nothing instead of another customer's data.
- Negative: all customers share a database (ADR-0014's dump recovery is
  cluster-wide, not per customer); a noisy tenant affects the others; RLS only
  binds if the runtime role is configured correctly (see the runbook).
- Where the code differs from the earlier plan, the code wins: there is no
  separate migrator database URL (migrations and the app both read
  `DATABASE_URL`; the role split is an operations convention, see
  `rls-database-roles.md`), and the operator's `/me/context` is a clean 403
  rather than an operator-shaped context.

## Improvements
1. Enforce the role split in config (a separate migration URL).
2. Rate-limit keys per organisation.
3. Per-organisation backup and restore tooling on top of ADR-0014.

## Resilience & <1s response rules
- Scoping adds one equality predicate on an indexed column; the membership
  lookup is one primary-key read per request.
- Scheduled jobs run each organisation in its own scope and skip suspended ones,
  so one organisation's failure does not stop the others.
- A suspended or unavailable organisation fails fast with 403 before any business query.
