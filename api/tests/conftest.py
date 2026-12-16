import contextlib
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import StaticPool, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.common import tenancy
from app.common.database import Base, get_db
from app.common.security import create_access_token
from app.lib.config import settings
from app.main import app
from app.modules.owner.models import FIRST_ORGANISATION_ID, OwnerProfile

#: Slug of the organisation every test runs in unless it scopes itself.
FIRST_ORGANISATION_SLUG = "first"

#: A valid one-pixel PNG, for image uploads.
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)

# Every test acts in the first organisation unless it binds a session to
# another one or scopes itself (``tenancy.organisation_scope``). Production
# code never sets this fallback: there, no organisation in scope is an error.
tenancy.set_fallback_organisation(FIRST_ORGANISATION_ID)

# The whole suite drives the shared `app` through one unauthenticated
# TestClient, so every request lands in a single rate-limit bucket
# ("testclient"). With the production limiter active (60 req/min) the suite
# trips 429s once it makes >60 requests inside a sliding minute — a
# timing-dependent flake, not a product signal. Rate-limit behaviour has its
# own dedicated coverage (test_rate_limit.py builds an isolated app and
# re-enables the limiter via monkeypatch; test_rate_limiter.py mocks
# settings), so it stays fully tested. The middleware reads this setting on
# every dispatch, so flipping it here is sufficient.
settings.RATE_LIMIT_ENABLED = False

# Prefer the real PostgreSQL database (provided by the CI service via
# DATABASE_URL) so Postgres-only constructs - gen_random_uuid(),
# partial/GIN indexes, with_for_update(), pg_advisory_xact_lock,
# case/extract/cast - are actually exercised. Fall back to in-memory
# SQLite for local pure-logic runs when no database is configured.
DATABASE_URL = os.getenv("DATABASE_URL")
USING_POSTGRES = bool(DATABASE_URL) and DATABASE_URL.startswith("postgresql")


def _require_test_database(url: str) -> None:
    """Fail closed before the suite can drop_all a non-test database.

    ``setup_db`` runs ``Base.metadata.drop_all`` against whatever
    ``DATABASE_URL`` points at. Running the suite with a dev or prod URL
    exported would silently wipe that database, so we refuse to build an
    engine at all unless the database *name* clearly marks it as a test
    database (CI uses ``prioritech_test``).
    """
    db_name = make_url(url).database or ""
    if "test" not in db_name.lower():
        raise RuntimeError(
            "Refusing to run the test suite against DATABASE_URL database "
            f"{db_name!r}: the suite drops and recreates every table, and the "
            "database name does not contain 'test'. Point DATABASE_URL at a "
            "dedicated test database (e.g. 'prioritech_test'), or unset it "
            "to run against in-memory SQLite."
        )


if USING_POSTGRES:
    _require_test_database(DATABASE_URL)
    engine = create_engine(DATABASE_URL, future=True)
else:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

_TENANT_ROLES = ("admin", "manager", "member")
_auto_memberships = {"enabled": True}


@event.listens_for(TestingSessionLocal, "before_flush")
def _keep_first_organisation_memberships(session, _flush_context, _instances):
    """Give every organisation user a membership of the first organisation.

    Tests written before organisations were plural create a ``User`` with a
    role and expect it to work; a membership is what authentication checks
    now. New users get one, and a changed role or activation is copied onto
    it. Tests about several organisations switch this off with the
    ``own_memberships`` fixture and create memberships themselves.

    Only users a test creates directly: inside a request or an
    ``organisation_scope`` (an invitation, say) the application makes the
    membership itself.
    """
    if not _auto_memberships["enabled"]:
        return
    if session.info.get(tenancy._SESSION_ORGANISATION) or tenancy._organisation.get():
        return
    from app.modules.auth.models import User
    from app.modules.members.models import OrganisationMembership

    for obj in list(session.new):
        if isinstance(obj, User) and _role(obj) in _TENANT_ROLES:
            if obj.id is None:
                obj.id = uuid.uuid4()
            session.add(
                OrganisationMembership(
                    owner_profile_id=FIRST_ORGANISATION_ID,
                    user_id=obj.id,
                    role=_role(obj),
                    status="deactivated" if obj.is_active is False else "active",
                )
            )
    for obj in list(session.dirty):
        if not isinstance(obj, User) or _role(obj) not in _TENANT_ROLES:
            continue
        membership = session.get(
            OrganisationMembership, (FIRST_ORGANISATION_ID, obj.id)
        )
        if membership is None:
            continue
        membership.role = _role(obj)
        if membership.status != "invited":
            membership.status = "deactivated" if obj.is_active is False else "active"


def _role(user) -> str:
    """The user's role as stored (``member`` until the column default applies)."""
    role = user.role or "member"
    return getattr(role, "value", role)


@pytest.fixture
def own_memberships():
    """Turn off automatic first-organisation memberships for this test."""
    _auto_memberships["enabled"] = False
    yield
    _auto_memberships["enabled"] = True


def token_for(user, organisation_id=FIRST_ORGANISATION_ID) -> str:
    """An access token acting in ``organisation_id`` (default: the first)."""
    claims = {"org": str(organisation_id)} if organisation_id else None
    return create_access_token(subject=str(user.id), extra=claims)


def auth_headers(user, organisation_id=FIRST_ORGANISATION_ID) -> dict[str, str]:
    """``Authorization`` header for ``user`` acting in ``organisation_id``."""
    return {"Authorization": f"Bearer {token_for(user, organisation_id)}"}


def create_organisation(db, name: str, slug: str) -> OwnerProfile:
    """Add another organisation (tests of several organisations)."""
    profile = OwnerProfile(full_name=name, slug=slug)
    db.add(profile)
    db.commit()
    return profile


#: The design export's catalogue: the eight Microsoft 365 SKUs with their USD
#: list price per seat per month (``Quotes___Pricing.svg``). Production data
#: only gets it through the products migration; tests that price quotes seed
#: it with ``design_catalogue`` / ``seed_design_catalogue``.
DESIGN_CATALOGUE = (
    ("Microsoft 365 Business Basic", "6.00"),
    ("Microsoft 365 Business Standard", "12.50"),
    ("Microsoft 365 Business Premium", "22.00"),
    ("Microsoft 365 E3", "36.00"),
    ("Microsoft 365 E5", "57.00"),
    ("Exchange Online Plan 1", "4.00"),
    ("Teams Phone Standard", "8.00"),
    ("Copilot for Microsoft 365", "30.00"),
)


def seed_design_catalogue(db, organisation_id=FIRST_ORGANISATION_ID) -> list:
    """Give an organisation the design catalogue (active, positions 1..8)."""
    from decimal import Decimal

    from app.modules.products.models import Product

    products = []
    with tenancy.organisation_scope(organisation_id, db):
        for position, (name, price) in enumerate(DESIGN_CATALOGUE, start=1):
            product = Product(name=name, usd_price=Decimal(price), position=position)
            db.add(product)
            products.append(product)
        db.commit()
        for product in products:
            db.refresh(product)
    return products


@pytest.fixture
def design_catalogue(db):
    """The first organisation's catalogue, seeded with the design SKUs."""
    return seed_design_catalogue(db)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "no_db: test is a pure in-memory check and must skip schema building",
    )


@pytest.fixture(autouse=True)
def setup_db(request):
    """Provide each test a clean schema.

    Drop first so a schema left behind by a previously aborted run cannot
    cause cross-test contamination or partial-state failures; then create,
    then drop on teardown.

    Tests marked ``no_db`` are pure in-memory checks (e.g. schema-metadata
    invariants) and skip schema building entirely, so they still run and
    report even when create_all itself would fail.
    """
    if request.node.get_closest_marker("no_db"):
        yield
        return
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    # The first organisation exists in every deployment (the tenancy
    # migration creates it), so it exists in every test.
    with engine.begin() as connection:
        connection.execute(
            OwnerProfile.__table__.insert().values(
                id=FIRST_ORGANISATION_ID,
                full_name=settings.APP_NAME,
                slug=FIRST_ORGANISATION_SLUG,
            )
        )
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def reset_auth_throttle():
    """Reset the process-level auth throttle store between tests.

    Both the throttle counter and the refresh-token denylist are lru_cache
    singletons shared across the whole process. Without clearing them, attempt
    counts and revoked jtis would leak between tests that reuse the same email
    or token and could trip limits / reject tokens spuriously.
    """
    from app.common.document_email import _send_limit_store
    from app.modules.auth.service import (
        _auth_throttle_store,
        _refresh_token_denylist,
    )

    _auth_throttle_store.cache_clear()
    _send_limit_store.cache_clear()
    _refresh_token_denylist.cache_clear()
    yield
    _auth_throttle_store.cache_clear()
    _send_limit_store.cache_clear()
    _refresh_token_denylist.cache_clear()


@pytest.fixture(autouse=True)
def reset_settings_cache():
    """Forget cached organisation settings between tests.

    The cache is process-wide (it serves PDF formatting and the reporting
    date without a session); each test builds a fresh schema, so an entry
    left by an earlier test would describe an organisation that no longer
    exists.
    """
    from app.modules.settings import cache

    cache.invalidate()
    yield
    cache.invalidate()


@pytest.fixture
def db():
    """Provide a test database session."""
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db):
    """Provide a test HTTP client with overridden DB dependency."""

    def override_get_db():
        try:
            yield db
        finally:
            # The request bound the shared session to its token's
            # organisation; the test continues in the first organisation.
            # (The binding is dropped even if re-applying it to a failed
            # transaction raises; the next transaction starts clean.)
            with contextlib.suppress(SQLAlchemyError):
                tenancy.bind(db, None)

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
