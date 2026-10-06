"""Organisation (tenant) scoping for business records.

Every business row belongs to one organisation (``owner_profiles``) through
an ``owner_profile_id`` column (ADR-0015). Two layers keep one
organisation's records out of another's requests:

1. **The ORM.** Tables that mix in :class:`TenantScoped` are filtered to the
   organisation in scope on every ORM ``SELECT``, ``UPDATE`` and ``DELETE``
   (``with_loader_criteria``), and new rows are stamped with it on flush.
   Reading or writing one of these tables with no organisation in scope
   raises :class:`TenancyError` instead of returning every organisation's
   rows.
2. **PostgreSQL row-level security.** Each tenant table has a policy that
   compares ``owner_profile_id`` with the ``app.current_org`` setting, which
   is set at the start of every transaction. A query the ORM does not see
   (raw SQL, a forgotten filter) returns nothing rather than another
   organisation's rows. The policy only binds a role that is neither a
   superuser nor the owner of the tables without ``FORCE`` (see the
   runbook); ``/health/detailed`` reports whether it is enforced.

The organisation in scope comes, in order, from the session
(:func:`bind`, set by authentication from the token's ``org`` claim), the
context (:func:`organisation_scope`, used by jobs and scripts, and set per
request for code that has no session), then the process fallback, which
only the test suite sets.

Work that legitimately spans organisations (the platform console, the
scheduler looping over organisations, migrations) runs inside
:func:`bypass`, which switches both layers off for that session.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy import ForeignKey, event, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.engine import Connection
from sqlalchemy.orm import (
    Mapped,
    ORMExecuteState,
    Session,
    declared_attr,
    mapped_column,
    with_loader_criteria,
)

#: Transaction-local PostgreSQL settings read by the row-level policies.
ORGANISATION_SETTING = "app.current_org"
BYPASS_SETTING = "app.rls_bypass"

#: Name of the row-level policy on every tenant table.
POLICY_NAME = "organisation_isolation"

_SESSION_ORGANISATION = "tenancy.organisation_id"
_SESSION_BYPASS = "tenancy.bypass"

_organisation: ContextVar[uuid.UUID | None] = ContextVar(
    "tenancy_organisation_id", default=None
)
_bypassed: ContextVar[bool] = ContextVar("tenancy_bypass", default=False)
_fallback_organisation: uuid.UUID | None = None


class TenancyError(RuntimeError):
    """A business record was read or written with no organisation in scope,
    or written into an organisation other than the one in scope."""


class TenantScoped:
    """Mixin for a table whose every row belongs to one organisation."""

    @declared_attr
    def owner_profile_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(
            UUID(as_uuid=True),
            ForeignKey("owner_profiles.id"),
            nullable=False,
            index=True,
            comment="Organisation this row belongs to",
        )


class OrganisationStamped:
    """Mixin for a log table whose rows usually belong to one organisation.

    The column is stamped from the organisation in scope when there is one
    and left empty otherwise (sign-in events, platform actions). Reads are
    not filtered automatically: every reader filters explicitly.
    """

    @declared_attr
    def owner_profile_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(
            UUID(as_uuid=True),
            ForeignKey("owner_profiles.id"),
            nullable=True,
            index=True,
            comment="Organisation the row belongs to (null = none in scope)",
        )


# The organisation in scope


def organisation_id(session: Session | None = None) -> uuid.UUID | None:
    """The organisation in scope for ``session``, or None."""
    if session is not None:
        bound = session.info.get(_SESSION_ORGANISATION)
        if bound is not None:
            return bound
    return _organisation.get() or _fallback_organisation


def require_organisation_id(session: Session | None = None) -> uuid.UUID:
    """The organisation in scope; raises :class:`TenancyError` if none."""
    found = organisation_id(session)
    if found is None:
        raise TenancyError("No organisation is in scope for this operation.")
    return found


def is_bypassed(session: Session | None = None) -> bool:
    """Whether organisation scoping is switched off for ``session``."""
    if session is not None and session.info.get(_SESSION_BYPASS):
        return True
    return _bypassed.get()


def bind(session: Session, organisation: uuid.UUID | None) -> None:
    """Scope ``session`` to one organisation (or unbind it with None).

    Applies to the transaction already open, if any, and to every later one.
    """
    if organisation is None:
        session.info.pop(_SESSION_ORGANISATION, None)
    else:
        session.info[_SESSION_ORGANISATION] = _as_uuid(organisation)
    _apply_to_open_transaction(session)


def set_request_organisation(organisation: uuid.UUID) -> None:
    """Scope the current request's context (for code with no session).

    Called from an async dependency, so the value is visible to the sync
    dependencies and endpoint that run after it; the request's task owns the
    context, so nothing leaks into the next request.
    """
    _organisation.set(_as_uuid(organisation))


@contextmanager
def organisation_scope(
    organisation: uuid.UUID, session: Session | None = None
) -> Iterator[None]:
    """Run a block in one organisation (jobs, scripts, email delivery)."""
    organisation = _as_uuid(organisation)
    token = _organisation.set(organisation)
    previous = session.info.get(_SESSION_ORGANISATION) if session is not None else None
    if session is not None:
        bind(session, organisation)
    try:
        yield
    finally:
        _organisation.reset(token)
        if session is not None:
            bind(session, previous)


@contextmanager
def bypass(session: Session | None = None) -> Iterator[None]:
    """Switch organisation scoping off for a block (cross-organisation work)."""
    token = _bypassed.set(True)
    previous = session.info.get(_SESSION_BYPASS) if session is not None else None
    if session is not None:
        session.info[_SESSION_BYPASS] = True
        _apply_to_open_transaction(session)
    try:
        yield
    finally:
        _bypassed.reset(token)
        if session is not None:
            if previous:
                session.info[_SESSION_BYPASS] = previous
            else:
                session.info.pop(_SESSION_BYPASS, None)
            _apply_to_open_transaction(session)


def set_fallback_organisation(organisation: uuid.UUID | None) -> None:
    """The organisation used when nothing else is in scope.

    For the test suite only: the application never sets it, so a code path
    that forgets to scope itself fails instead of landing in some
    organisation.
    """
    global _fallback_organisation
    _fallback_organisation = _as_uuid(organisation) if organisation else None


def storage_directory(*parts: str, session: Session | None = None) -> str:
    """A storage directory inside the organisation in scope.

    Every organisation's files live under ``tenants/<id>/`` so one
    organisation's keys can never name another's objects, and an
    organisation's files can be exported or removed as one prefix.
    """
    return "/".join(
        ["tenants", str(require_organisation_id(session)), *(str(p) for p in parts)]
    )


def _as_uuid(value: Any) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


# The row-level security settings


def _apply_settings(session: Session, connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        return
    organisation = organisation_id(session)
    connection.execute(
        text(
            "SELECT set_config(:org_name, :org, true), "
            "set_config(:bypass_name, :bypass, true)"
        ),
        {
            "org_name": ORGANISATION_SETTING,
            "org": str(organisation) if organisation else "",
            "bypass_name": BYPASS_SETTING,
            "bypass": "on" if is_bypassed(session) else "off",
        },
    )


def _apply_to_open_transaction(session: Session) -> None:
    if session.in_transaction():
        _apply_settings(session, session.connection())


@event.listens_for(Session, "after_begin")
def _on_begin(session: Session, transaction: Any, connection: Connection) -> None:
    _apply_settings(session, connection)


# The ORM layer


def _is_tenant_mapper(mapper: Any) -> bool:
    return isinstance(getattr(mapper, "class_", None), type) and issubclass(
        mapper.class_, TenantScoped
    )


@event.listens_for(Session, "do_orm_execute")
def _scope_statement(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.is_column_load or state.is_relationship_load:
        return
    session = state.session
    if is_bypassed(session):
        return
    organisation = organisation_id(session)
    if organisation is None:
        if any(_is_tenant_mapper(mapper) for mapper in state.all_mappers):
            raise TenancyError(
                "No organisation is in scope for a query on "
                + ", ".join(
                    mapper.class_.__name__
                    for mapper in state.all_mappers
                    if _is_tenant_mapper(mapper)
                )
            )
        return
    state.statement = state.statement.options(
        with_loader_criteria(
            TenantScoped,
            lambda cls: cls.owner_profile_id == organisation,
            include_aliases=True,
        )
    )


@event.listens_for(Session, "before_flush")
def _stamp_new_rows(session: Session, flush_context: Any, instances: Any) -> None:
    organisation = organisation_id(session)
    bypassed = is_bypassed(session)
    for obj in session.new:
        if isinstance(obj, TenantScoped):
            if obj.owner_profile_id is None:
                if organisation is None:
                    raise TenancyError(
                        f"No organisation is in scope for a new {type(obj).__name__}."
                    )
                obj.owner_profile_id = organisation
            elif (
                organisation is not None
                and obj.owner_profile_id != organisation
                and not bypassed
            ):
                raise TenancyError(
                    f"A {type(obj).__name__} cannot be written into another "
                    "organisation."
                )
        elif (
            isinstance(obj, OrganisationStamped)
            and obj.owner_profile_id is None
            and organisation is not None
        ):
            obj.owner_profile_id = organisation


# Row-level security DDL

_POLICY_EXPRESSION = (
    f"current_setting('{BYPASS_SETTING}', true) = 'on' "
    f"OR owner_profile_id = NULLIF(current_setting('{ORGANISATION_SETTING}', true), '')::uuid"
)


def row_security_sql(table: str) -> str:
    """Enable and force row-level security on one tenant table."""
    return (
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;\n"
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;\n"
        f"DROP POLICY IF EXISTS {POLICY_NAME} ON {table};\n"
        f"CREATE POLICY {POLICY_NAME} ON {table}\n"
        f"    USING ({_POLICY_EXPRESSION})\n"
        f"    WITH CHECK ({_POLICY_EXPRESSION});"
    )


def drop_row_security_sql(table: str) -> str:
    """Undo :func:`row_security_sql`."""
    return (
        f"DROP POLICY IF EXISTS {POLICY_NAME} ON {table};\n"
        f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;\n"
        f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;"
    )


def tenant_tables() -> list[str]:
    """Every table that mixes in :class:`TenantScoped`, by name."""
    from app.common.database import Base

    return sorted(
        mapper.local_table.name
        for mapper in Base.registry.mappers
        if _is_tenant_mapper(mapper)
    )


def row_security_status(db: Session) -> dict[str, Any]:
    """Whether row-level security binds the connected role, for health.

    ``enforced`` is true only when every tenant table has the policy with
    ``FORCE`` and the role can neither skip policies (superuser,
    ``BYPASSRLS``) nor own the tables without ``FORCE``.
    """
    if db.get_bind().dialect.name != "postgresql":
        return {"enforced": False, "reason": "not PostgreSQL"}
    role = db.execute(
        text(
            "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user"
        )
    ).one()
    tables = tenant_tables()
    rows = db.execute(
        text(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, "
            "EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid "
            "AND p.polname = :policy) AS has_policy "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = current_schema() AND c.relname = ANY(:tables)"
        ),
        {"policy": POLICY_NAME, "tables": tables},
    ).all()
    found = {row.relname: row for row in rows}
    missing = [
        table
        for table in tables
        if table not in found
        or not (
            found[table].relrowsecurity
            and found[table].relforcerowsecurity
            and found[table].has_policy
        )
    ]
    reason = None
    if role.rolsuper:
        reason = f"role {role.rolname} is a superuser"
    elif role.rolbypassrls:
        reason = f"role {role.rolname} has BYPASSRLS"
    elif missing:
        reason = "tables without the policy: " + ", ".join(missing)
    return {
        "enforced": reason is None,
        "reason": reason,
        "role": role.rolname,
        "tables": len(tables),
    }


def install_row_security(target: Any, connection: Connection, **_: Any) -> None:
    """``after_create`` hook: row-level security on every tenant table."""
    if connection.dialect.name != "postgresql":
        return
    for table in tenant_tables():
        connection.exec_driver_sql(row_security_sql(table))
