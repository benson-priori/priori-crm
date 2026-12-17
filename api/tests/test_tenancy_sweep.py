"""Sweep tests for multi-organisation gaps: CORS, export stamps, the
platform operator's context, and isolation over every tenant table."""

import datetime as dt
import enum
import uuid
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from app.common import tenancy
from app.common.database import Base
from app.lib.config import settings
from app.modules.owner.models import FIRST_ORGANISATION_ID
from tests.conftest import (
    DATABASE_URL,
    USING_POSTGRES,
    auth_headers,
    create_organisation,
    engine,
)
from tests.test_organisations import _person

postgres_only = pytest.mark.skipif(not USING_POSTGRES, reason="PostgreSQL only")


# CORS


def test_default_cors_headers_allow_the_organisation_header():
    assert "X-Organisation-Id" in settings.cors_allow_headers_list


def test_preflight_with_the_organisation_header_succeeds(client):
    origin = settings.cors_origins_list[0]
    resp = client.options(
        "/api/v1/vendors",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,x-organisation-id",
        },
    )
    assert resp.status_code == 200, resp.text
    allowed = resp.headers["access-control-allow-headers"].lower()
    assert "x-organisation-id" in allowed
    assert resp.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize("path", ["/api/v1/ping", "/api/v1/vendors"])
def test_another_site_is_not_let_in(client, path):
    """Also on an error, which writes its headers itself."""
    for origin in ("https://priori-crm-ou38-evil.vercel.app", "null"):
        resp = client.get(path, headers={"Origin": origin})
        assert "access-control-allow-origin" not in resp.headers


# Export stamps


def _fake_request():
    return SimpleNamespace(state=SimpleNamespace(), query_params={})


def test_export_stamps_are_multi_tenant_and_name_the_organisation(db):
    from app.modules.reports import audit as report_audit
    from app.modules.sales_desk import audit as desk_audit

    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id):
        stamps = [
            report_audit._payload(
                _fake_request(),
                report_type="sales",
                success=True,
                failure=None,
                period={},
            ),
            desk_audit._payload(
                _fake_request(), export_type="pipeline", success=True, failure=None
            ),
        ]
    for stamp in stamps:
        assert stamp["deployment_boundary"] == "multi_tenant"
        assert stamp["owner_profile_id"] == str(beta.id)


# Platform operator context


def test_operator_context_is_a_clean_403_no_organisation(client, db):
    operator = _person(db, "operator@platform.co.ke", "platform_operator")
    tenancy.set_fallback_organisation(None)
    try:
        resp = client.get("/api/v1/me/context", headers=auth_headers(operator, None))
    finally:
        tenancy.set_fallback_organisation(FIRST_ORGANISATION_ID)
    assert resp.status_code == 403
    assert resp.json()["error_code"] == "NO_ORGANISATION"


# Isolation over every tenant table


def _sample(column: sa.Column):
    """A value for a required column, or raise LookupError."""
    kind = column.type
    if isinstance(kind, sa.Enum):
        if kind.enum_class is not None and issubclass(kind.enum_class, enum.Enum):
            return next(iter(kind.enum_class)).name
        return kind.enums[0]
    if isinstance(kind, sa.Boolean):
        return False
    if isinstance(kind, sa.Integer):
        return 1
    if isinstance(kind, sa.Numeric):
        return 0
    if isinstance(kind, sa.DateTime):
        return dt.datetime.now(dt.UTC)
    if isinstance(kind, sa.Date):
        return dt.date.today()
    if isinstance(kind, sa.JSON):
        return {}
    if kind.__class__.__name__ == "UUID":
        return uuid.uuid4()
    if isinstance(kind, sa.String):  # includes Text
        text = uuid.uuid4().hex
        return text[: kind.length] if kind.length else text
    raise LookupError(str(kind))


def _row(table: sa.Table, organisation) -> dict | None:
    """A minimal row for ``table`` in ``organisation``, or None when it needs
    other rows (foreign keys) or values a generic builder cannot invent."""
    values: dict = {}
    for column in table.columns:
        if column.name == "owner_profile_id":
            values[column.name] = organisation
            continue
        if (
            column.nullable
            or column.default is not None
            or column.server_default is not None
        ):
            continue
        if column.foreign_keys:
            return None
        try:
            values[column.name] = _sample(column)
        except LookupError:
            return None
    return values


def _build_rows(db, beta) -> dict[str, sa.Table]:
    """One row in each organisation for every table built generically."""
    built: dict[str, sa.Table] = {}
    with tenancy.bypass(db):
        for name in tenancy.tenant_tables():
            table = Base.metadata.tables[name]
            rows = [_row(table, FIRST_ORGANISATION_ID), _row(table, beta.id)]
            if any(row is None for row in rows):
                continue
            try:
                with db.begin_nested():
                    for row in rows:
                        db.execute(table.insert().values(**row))
            except sa.exc.DBAPIError:
                continue  # a check constraint or trigger needs real data
            built[name] = table
        db.commit()
    return built


def _mapped_class(table_name: str):
    for mapper in Base.registry.mappers:
        if mapper.local_table.name == table_name:
            return mapper.class_
    raise AssertionError(table_name)


@postgres_only
def test_every_buildable_tenant_table_is_isolated(db):
    """ORM criteria and row-level security both hide the other organisation.

    Tables whose rows need parents (foreign keys other than the organisation),
    or values a generic builder cannot invent, are skipped here; the vendor
    tests in test_organisations.py and the module suites cover those through
    real services. The skipped names appear in the assertion message below.
    """
    beta = create_organisation(db, "Beta", "beta")
    built = _build_rows(db, beta)
    everything = set(tenancy.tenant_tables())
    assert "vendors" in built, f"skipped: {sorted(everything - set(built))}"

    # ORM: each organisation sees exactly its own row.
    for name in built:
        cls = _mapped_class(name)
        for organisation in (FIRST_ORGANISATION_ID, beta.id):
            with tenancy.organisation_scope(organisation, db):
                rows = db.query(cls).all()
                assert len(rows) == 1, name
                assert rows[0].owner_profile_id == organisation, name
        db.rollback()

    # Database: a role the policies bind sees the same, bypass off.
    role = f"rls_sweep_{sa.engine.make_url(DATABASE_URL).database}"
    with engine.connect() as connection:
        connection.execute(sa.text(f'DROP ROLE IF EXISTS "{role}"'))
        connection.execute(sa.text(f'CREATE ROLE "{role}" NOLOGIN'))
        for name in built:
            connection.execute(sa.text(f'GRANT SELECT ON "{name}" TO "{role}"'))
        connection.commit()
        try:
            connection.execute(sa.text(f'SET ROLE "{role}"'))

            def count(name: str, org: str, bypass: str = "off") -> int:
                connection.execute(
                    sa.text(
                        "SELECT set_config('app.current_org', :org, false), "
                        "set_config('app.rls_bypass', :bypass, false)"
                    ),
                    {"org": org, "bypass": bypass},
                )
                # The name is a table of our own metadata, never input.
                return connection.execute(
                    sa.text(f'SELECT count(*) FROM "{name}"')  # noqa: S608
                ).scalar_one()

            for name in built:
                assert count(name, str(beta.id)) == 1, name
                assert count(name, str(FIRST_ORGANISATION_ID)) == 1, name
                assert count(name, "") == 0, name
                assert count(name, "", "on") == 2, name
        finally:
            connection.rollback()
            connection.execute(sa.text("RESET ROLE"))
            for name in built:
                connection.execute(sa.text(f'REVOKE ALL ON "{name}" FROM "{role}"'))
            connection.execute(sa.text(f'DROP ROLE IF EXISTS "{role}"'))
            connection.commit()
