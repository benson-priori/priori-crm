# Roles and permissions

Status: requirement captured, not yet designed. Lands as **ADR-0012**, which
`docs/adr/README.md` reserves for `duo/feature/67-context-aware-access-control`.

> **The requirement, in one line.** Permissions must be tracked **up to the
> user level, not only by role** — a role is a starting bundle, and an
> individual person can be granted or denied a permission on top of it.

Owner's words, 2026-10-06: *"we need roles and permissions management,
permissions tracked up to the user level not only by roles."*

## Progress

| Date | Change |
| --- | --- |
| 2026-10-06 | Requirement captured from the owner: per-user permissions, not role-only. Local development must also let one developer sign in as each role to see the app as that role. Nothing designed or built yet. |

## Where we start

Authorization today is a single role string per person, per organisation.

| Piece | Today |
| --- | --- |
| Roles | `ADMIN`, `MANAGER`, `MEMBER` (`app/constants/enums.py`), plus `PLATFORM_OPERATOR` as a **disjoint axis**, never a rung above ADMIN (ADR-0011) |
| Where the role lives | On the membership, one per organisation (ADR-0015); the token carries the role for the organisation in its `org` claim |
| How it is enforced | `require_role(...)` and `require_privileged()` in `app/common/dependencies.py`, on about 15 endpoints; each compares the caller's one role against an allowed set |
| Separately gated | Module entitlements per organisation, granted by the platform operator (ADR-0011). This is **not** a permission — it decides whether a module exists for that organisation at all |
| On screen | `useCanEditOwner()` mirrors the backend's owner-write roles; Settings tabs appear by role |

Two properties of today's model are the reason for this work:

- **A role is the only unit.** There is no way to say "this one manager may
  not delete invoices" or "this member may approve purchase orders", short of
  moving the person to another role and changing what that role means for
  everyone in it.
- **The check is a set membership test**, so a permission has no name of its
  own. `ForbiddenException` already carries a `required_permission` string,
  but it is filled with a rendered role list (`"admin/manager"`), not a
  permission.

## What it has to become

A permission is the unit of authority; a role is a named bundle of
permissions; a person's effective permissions are their role's bundle with
per-user grants and revocations layered on top.

```
effective(user, organisation) =
      permissions(role of their membership in that organisation)
    + per-user grants      (this person, additionally, may ...)
    - per-user revocations (this person, despite their role, may not ...)
```

Every layer is per organisation: the same person may be an admin in one
organisation and a member in another, and an override must not leak across.

### Constraints this must respect

- **Organisation comes from the token.** An override is scoped to one
  membership, never to the account globally (ADR-0015).
- **The operator axis stays disjoint.** `PLATFORM_OPERATOR` is not a bundle
  of tenant permissions and must never be satisfiable by accumulating them
  (ADR-0011). It is administration of organisations, not access to their data.
- **Module entitlements sit above permissions.** A permission inside a module
  the organisation does not have is unreachable regardless of grants.
- **Two layers of isolation stay.** Permissions decide *what* a person may do;
  tenancy and row-level security decide *whose rows* they may touch. A
  permission must never be able to widen the organisation scope.
- **Every change is audited.** Granting or revoking at the user level is a
  privilege change and belongs in the audit trail with actor, subject, before
  and after — the same standard as the settings history.
- **Show only what works.** A permission appears in the UI once the API
  enforces it.

## Local development: signing in as each role

Required alongside the model, and useful immediately:

> A developer must be able to sign in as **each role** against their local
> database and see the app as that role sees it.

Today `scripts/seed_user.py` already takes a `role`, and the API prints the
sign-in OTP to its terminal in development rather than emailing it
(`scripts/run_api.ps1`), so this is reachable now — it needs one seeded
account per role and a note in the development guide. See
[the local dev section](#local-dev-accounts) once it is written.

This must survive the permissions work: when permissions become per-user,
the development accounts need to cover **a role plus an override**, not only
the three plain roles, or the override path never gets exercised by hand.

## Open questions

Nothing below is decided.

- **Permission granularity.** Per action (`invoice.delete`), per module and
  verb (`invoices:write`), or per action with a resource qualifier? Finer is
  more faithful and more to maintain.
- **Are roles editable?** Fixed bundles that only the override layer bends, or
  organisation-defined roles? Editable roles plus per-user overrides is two
  mechanisms for one job; fixed roles plus overrides may be enough.
- **Who may grant.** Admin only, or a `permissions.manage` permission that is
  itself grantable? The second is more consistent and more dangerous.
- **Revocation below the role floor.** May a revocation take away something
  the role defines, or only grants add? Subtraction is what makes "this one
  manager may not delete" expressible, which is half the requirement.
- **Where it is resolved.** Computed per request, or baked into the token at
  sign-in and switch? The token is already the authority for the
  organisation; permissions in the token means a revocation waits for the
  next refresh.
- **UI surface.** A Permissions tab beside Members in Settings, or a panel on
  each member? The per-user layer argues for the member's own screen.

## Sources

- `docs/adr/0011-platform-operator-and-tenant-scoped-module-entitlements.md` — the disjoint operator axis, module entitlements
- `docs/adr/0015-organisations-as-tenants.md` — membership, the `org` claim, per-organisation roles
- `docs/adr/README.md` — ADR-0012 reserved for `duo/feature/67-context-aware-access-control`
- `docs/plans/organisation-settings-preferences-switcher.md` — "Roles per organisation" is listed there as a decision deferred to this work
- `api/app/common/dependencies.py` — `require_role`, `require_privileged`
- `api/app/constants/enums.py` — `UserRole`
