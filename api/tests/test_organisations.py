"""Organisations (ADR-0015): isolation, sign-in and switching, the platform
console, members across organisations, per-organisation jobs, and moving an
organisation in from another deployment."""

import uuid
from datetime import date, timedelta
from unittest.mock import patch

import pytest
import sqlalchemy as sa
from fastapi.security import HTTPAuthorizationCredentials

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.security import decode_access_token, hash_password
from app.common.tenancy import TenancyError
from app.modules.auth.models import User
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import FIRST_ORGANISATION_ID, OwnerProfile
from app.modules.vendors.models import Vendor
from tests.conftest import (
    DATABASE_URL,
    USING_POSTGRES,
    auth_headers,
    create_organisation,
    engine,
)

PASSWORD = "Securepass123!"
postgres_only = pytest.mark.skipif(not USING_POSTGRES, reason="PostgreSQL only")


def _person(db, email: str, role: str = "member", **extra) -> User:
    user = User(
        email=email,
        password_hash=hash_password(PASSWORD),
        first_name="Ada",
        last_name="Obi",
        role=role,
        **extra,
    )
    db.add(user)
    db.commit()
    return user


def _join(db, user: User, organisation_id, role="member", status="active") -> None:
    db.add(
        OrganisationMembership(
            owner_profile_id=organisation_id, user_id=user.id, role=role, status=status
        )
    )
    db.commit()


def _vendor(db, organisation_id, name: str, email: str | None = None) -> uuid.UUID:
    with tenancy.organisation_scope(organisation_id, db):
        vendor = Vendor(vendor_name=name, email=email)
        db.add(vendor)
        db.commit()
        return vendor.id


def _vendor_names(db, organisation_id) -> set[str]:
    with tenancy.organisation_scope(organisation_id, db):
        return {v.vendor_name for v in db.query(Vendor).all()}


def _claims(token: str) -> dict:
    return decode_access_token(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    )


def _sign_in(client, email: str, organisation: str | None = None):
    with patch("app.modules.auth.service.AuthService._send_otp_email") as send:
        resp = client.post(
            "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
        )
    assert resp.status_code == 200, resp.text
    body = {"email": email, "code": send.call_args[0][1]}
    if organisation:
        body["organisation"] = organisation
    return client.post("/api/v1/auth/verify-otp", json=body)


# Isolation in the database layer


class TestIsolation:
    def test_queries_see_only_their_organisation(self, db):
        beta = create_organisation(db, "Beta", "beta")
        _vendor(db, FIRST_ORGANISATION_ID, "Alpha Supplies")
        _vendor(db, beta.id, "Beta Supplies")

        assert _vendor_names(db, FIRST_ORGANISATION_ID) == {"Alpha Supplies"}
        assert _vendor_names(db, beta.id) == {"Beta Supplies"}

    def test_no_organisation_in_scope_is_refused(self, db):
        tenancy.set_fallback_organisation(None)
        try:
            with pytest.raises(TenancyError):
                db.query(Vendor).all()
        finally:
            tenancy.set_fallback_organisation(FIRST_ORGANISATION_ID)

    def test_writing_into_another_organisation_is_refused(self, db):
        beta = create_organisation(db, "Beta", "beta")
        db.add(Vendor(vendor_name="Smuggled", owner_profile_id=beta.id))
        with pytest.raises(TenancyError):
            db.flush()
        db.rollback()

    def test_emails_are_unique_per_organisation_only(self, db):
        beta = create_organisation(db, "Beta", "beta")
        _vendor(db, FIRST_ORGANISATION_ID, "Alpha", "sales@acme.test")
        _vendor(db, beta.id, "Beta", "sales@acme.test")  # no conflict

    def test_numbering_is_per_organisation(self, db):
        from app.modules.invoices.service import InvoiceService

        beta = create_organisation(db, "Beta", "beta")
        first = InvoiceService(db)._generate_invoice_reference()
        with tenancy.organisation_scope(beta.id, db):
            other = InvoiceService(db)._generate_invoice_reference()
        assert first == other == "INV-0001"
        db.rollback()

    @postgres_only
    def test_row_level_security_hides_other_organisations(self, db):
        """A role the policies bind sees only the organisation it names."""
        beta = create_organisation(db, "Beta", "beta")
        _vendor(db, FIRST_ORGANISATION_ID, "Alpha Supplies")
        _vendor(db, beta.id, "Beta Supplies")
        role = f"rls_probe_{sa.engine.make_url(DATABASE_URL).database}"
        with engine.connect() as connection:
            connection.execute(sa.text(f'DROP ROLE IF EXISTS "{role}"'))
            connection.execute(sa.text(f'CREATE ROLE "{role}" NOLOGIN'))
            connection.execute(sa.text(f'GRANT SELECT ON vendors TO "{role}"'))
            connection.commit()
            try:
                connection.execute(sa.text(f'SET ROLE "{role}"'))

                def names(org: str, bypass: str = "off") -> set[str]:
                    connection.execute(
                        sa.text(
                            "SELECT set_config('app.current_org', :org, false), "
                            "set_config('app.rls_bypass', :bypass, false)"
                        ),
                        {"org": org, "bypass": bypass},
                    )
                    return set(
                        connection.execute(sa.text("SELECT vendor_name FROM vendors"))
                        .scalars()
                        .all()
                    )

                assert names(str(beta.id)) == {"Beta Supplies"}
                assert names(str(FIRST_ORGANISATION_ID)) == {"Alpha Supplies"}
                assert names("") == set()
                assert names("", "on") == {"Alpha Supplies", "Beta Supplies"}
            finally:
                connection.rollback()
                connection.execute(sa.text("RESET ROLE"))
                connection.execute(sa.text(f'REVOKE ALL ON vendors FROM "{role}"'))
                connection.execute(sa.text(f'DROP ROLE IF EXISTS "{role}"'))
                connection.commit()


# Isolation through the API


class TestApiIsolation:
    def test_a_token_reads_only_its_organisation(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        admin = _person(db, "admin@alpha.co.ke", "admin")
        _join(db, admin, beta.id, "admin")
        vendor = _vendor(db, beta.id, "Beta Supplies")

        url = f"/api/v1/vendors/{vendor}"
        assert client.get(url, headers=auth_headers(admin)).status_code == 404
        assert client.get(url, headers=auth_headers(admin, beta.id)).status_code == 200

    def test_a_tab_in_another_organisation_conflicts(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        admin = _person(db, "admin@alpha.co.ke", "admin")
        headers = {**auth_headers(admin), "X-Organisation-Id": str(beta.id)}
        resp = client.get("/api/v1/vendors", headers=headers)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == "ORGANISATION_MISMATCH"

    def test_a_token_for_an_organisation_you_left_is_refused(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        member = _person(db, "member@alpha.co.ke")
        resp = client.get("/api/v1/vendors", headers=auth_headers(member, beta.id))
        assert resp.status_code == 403
        assert resp.json()["error_code"] == "ORGANISATION_UNAVAILABLE"

    def test_a_suspended_organisation_is_refused(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        member = _person(db, "member@alpha.co.ke")
        _join(db, member, beta.id)
        beta.status = "suspended"
        db.commit()
        suspended = client.get("/api/v1/vendors", headers=auth_headers(member, beta.id))
        assert suspended.status_code == 403
        assert (
            client.get("/api/v1/vendors", headers=auth_headers(member)).status_code
            == 200
        )

    def test_the_role_is_the_one_held_in_the_organisation(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        person = _person(db, "both@alpha.co.ke", "admin")
        _join(db, person, beta.id, "member")
        assert (
            client.get("/api/v1/organisation/members", headers=auth_headers(person))
        ).status_code == 200
        assert (
            client.get(
                "/api/v1/organisation/members", headers=auth_headers(person, beta.id)
            )
        ).status_code == 403

    def test_owners_must_belong_to_the_organisation(self, db):
        """Deals and prospects can only be assigned to the organisation's people."""
        from app.common.exceptions import NotFoundException
        from app.modules.deals.service import DealService
        from app.modules.members.service import organisation_member

        beta = create_organisation(db, "Beta", "beta")
        outsider = _person(db, "outsider@alpha.co.ke")  # in the first only
        with tenancy.organisation_scope(beta.id, db):
            assert organisation_member(db, outsider.id) is None
            with pytest.raises(NotFoundException):
                DealService(db)._validate_owner(outsider.id)
        assert organisation_member(db, outsider.id).id == outsider.id


# Signing in, choosing and switching


class TestSignIn:
    def test_one_organisation_signs_straight_in(self, client, db):
        _person(db, "solo@alpha.co.ke")
        body = _sign_in(client, "solo@alpha.co.ke").json()
        assert body["organisation"]["slug"] == "first"
        assert body["choice_token"] is None
        assert _claims(body["access_token"])["org"] == str(FIRST_ORGANISATION_ID)

    def test_several_organisations_ask_for_a_choice(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        person = _person(db, "two@alpha.co.ke", "admin")
        _join(db, person, beta.id, "member")

        body = _sign_in(client, "two@alpha.co.ke").json()
        assert body["access_token"] is None
        assert {o["slug"] for o in body["organisations"]} == {"first", "beta"}

        chosen = client.post(
            "/api/v1/auth/select-organisation",
            json={
                "choice_token": body["choice_token"],
                "organisation_id": str(beta.id),
            },
        )
        assert chosen.status_code == 200, chosen.text
        tokens = chosen.json()
        assert tokens["organisation"]["slug"] == "beta"
        assert tokens["user"]["role"] == "member"  # the role held in Beta
        assert _claims(tokens["access_token"])["org"] == str(beta.id)

        again = client.post(
            "/api/v1/auth/select-organisation",
            json={
                "choice_token": body["choice_token"],
                "organisation_id": str(beta.id),
            },
        )
        assert again.status_code == 401

    def test_a_default_organisation_skips_the_choice(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        person = _person(db, "two@alpha.co.ke")
        _join(db, person, beta.id)
        first = _sign_in(client, "two@alpha.co.ke").json()
        client.post(
            "/api/v1/auth/select-organisation",
            json={
                "choice_token": first["choice_token"],
                "organisation_id": str(beta.id),
                "make_default": True,
            },
        )
        second = _sign_in(client, "two@alpha.co.ke").json()
        assert second["organisation"]["slug"] == "beta"

    def test_a_link_names_the_organisation(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        person = _person(db, "two@alpha.co.ke")
        _join(db, person, beta.id)
        body = _sign_in(client, "two@alpha.co.ke", organisation="beta").json()
        assert body["organisation"]["slug"] == "beta"

    def test_signing_in_accepts_invitations(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        person = _person(db, "invited@alpha.co.ke")
        _join(db, person, beta.id, status="invited")
        body = _sign_in(client, "invited@alpha.co.ke").json()
        assert {o["slug"] for o in body["organisations"]} == {"first", "beta"}
        membership = db.get(OrganisationMembership, (beta.id, person.id))
        db.refresh(membership)
        assert membership.status == "active"

    def test_no_active_organisation_refuses_sign_in(self, client, db, own_memberships):
        _person(db, "nobody@alpha.co.ke")
        assert _sign_in(client, "nobody@alpha.co.ke").status_code == 403

    def test_switching_moves_the_session_and_is_audited(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        person = _person(db, "two@alpha.co.ke", "admin")
        _join(db, person, beta.id, "manager")
        start = _sign_in(client, "two@alpha.co.ke", organisation="first").json()

        switched = client.post(
            "/api/v1/auth/switch-organisation",
            json={
                "organisation_id": str(beta.id),
                "refresh_token": start["refresh_token"],
            },
        )
        assert switched.status_code == 200, switched.text
        tokens = switched.json()
        assert tokens["organisation"]["slug"] == "beta"
        assert tokens["user"]["role"] == "manager"
        assert _claims(tokens["access_token"])["org"] == str(beta.id)

        reused = client.post(
            "/api/v1/auth/switch-organisation",
            json={
                "organisation_id": str(beta.id),
                "refresh_token": start["refresh_token"],
            },
        )
        assert reused.status_code == 401

        audited = {
            event.owner_profile_id
            for event in db.query(AuditEvent).filter(
                AuditEvent.action == "auth.organisation_switched"
            )
        }
        assert audited == {FIRST_ORGANISATION_ID, beta.id}

    def test_switching_needs_a_membership(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        _person(db, "solo@alpha.co.ke")
        start = _sign_in(client, "solo@alpha.co.ke").json()
        resp = client.post(
            "/api/v1/auth/switch-organisation",
            json={
                "organisation_id": str(beta.id),
                "refresh_token": start["refresh_token"],
            },
        )
        assert resp.status_code == 403

    def test_the_context_lists_your_organisations(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        person = _person(db, "two@alpha.co.ke")
        _join(db, person, beta.id)
        context = client.get(
            "/api/v1/me/context", headers=auth_headers(person, beta.id)
        )
        assert context.status_code == 200
        body = context.json()
        assert body["organisation"]["slug"] == "beta"
        assert {(o["slug"], o["current"]) for o in body["organisations"]} == {
            ("first", False),
            ("beta", True),
        }


# The platform console


class TestPlatformConsole:
    def _operator(self, db) -> User:
        return _person(db, "operator@platform.co.ke", "platform_operator")

    def test_create_an_organisation_with_its_first_admin(self, client, db):
        operator = self._operator(db)
        resp = client.post(
            "/api/v1/platform/owners",
            json={
                "name": "Veripay Ltd",
                "slug": "veripay",
                "adminEmail": "boss@veripay.co.ke",
                "adminFirstName": "Wanjiru",
                "adminLastName": "Kamau",
            },
            headers=auth_headers(operator, None),
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert (body["slug"], body["status"], body["members"]) == (
            "veripay",
            "active",
            1,
        )
        organisation = db.get(OwnerProfile, uuid.UUID(body["id"]))
        admin = db.query(User).filter(User.email == "boss@veripay.co.ke").one()
        membership = db.get(OrganisationMembership, (organisation.id, admin.id))
        assert (membership.role, membership.status) == ("admin", "invited")

        duplicate = client.post(
            "/api/v1/platform/owners",
            json={
                "name": "Other",
                "slug": "veripay",
                "adminEmail": "x@other.co.ke",
                "adminFirstName": "X",
                "adminLastName": "Y",
            },
            headers=auth_headers(operator, None),
        )
        assert duplicate.status_code == 409

    def test_suspend_and_reactivate(self, client, db):
        operator = self._operator(db)
        beta = create_organisation(db, "Beta", "beta")
        member = _person(db, "member@beta.co.ke")
        _join(db, member, beta.id)

        suspended = client.patch(
            f"/api/v1/platform/owners/{beta.id}",
            json={"status": "suspended"},
            headers=auth_headers(operator, None),
        )
        assert suspended.json()["status"] == "suspended"
        assert (
            client.get("/api/v1/vendors", headers=auth_headers(member, beta.id))
        ).status_code == 403
        client.patch(
            f"/api/v1/platform/owners/{beta.id}",
            json={"status": "active"},
            headers=auth_headers(operator, None),
        )
        assert (
            client.get("/api/v1/vendors", headers=auth_headers(member, beta.id))
        ).status_code == 200

        audit = client.get(
            "/api/v1/platform/audit",
            params={"organisationId": str(beta.id)},
            headers=auth_headers(operator, None),
        ).json()
        assert [e["action"] for e in audit["entries"]][:2] == [
            "organisation.reactivated",
            "organisation.suspended",
        ]

    def test_only_the_operator(self, client, db):
        admin = _person(db, "admin@alpha.co.ke", "admin")
        resp = client.get("/api/v1/platform/owners", headers=auth_headers(admin))
        assert resp.status_code == 403

    def test_the_operator_cannot_read_business_records(self, client, db):
        operator = self._operator(db)
        # Outside tests nothing falls back to an organisation.
        tenancy.set_fallback_organisation(None)
        try:
            resp = client.get("/api/v1/vendors", headers=auth_headers(operator, None))
        finally:
            tenancy.set_fallback_organisation(FIRST_ORGANISATION_ID)
        assert resp.status_code == 403
        assert resp.json()["error_code"] == "NO_ORGANISATION"


# Members across organisations


class TestMembersAcrossOrganisations:
    def test_inviting_an_existing_account_reveals_nothing(
        self, client, db, monkeypatch
    ):
        from app.lib.config import settings

        monkeypatch.setattr(settings, "AWS_ACCESS_KEY_ID", "configured")
        beta = create_organisation(db, "Beta", "beta")
        admin = _person(db, "admin@beta.co.ke", "admin")
        _join(db, admin, beta.id, "admin")
        existing = _person(db, "known@alpha.co.ke")

        with (
            patch("app.lib.email.EmailService.send_added_to_organisation") as added,
            patch("app.lib.email.EmailService.send_invitation") as invited,
        ):
            known = client.post(
                "/api/v1/organisation/members",
                json={
                    "email": "known@alpha.co.ke",
                    "firstName": "Someone",
                    "lastName": "Else",
                    "role": "member",
                },
                headers=auth_headers(admin, beta.id),
            )
            new = client.post(
                "/api/v1/organisation/members",
                json={
                    "email": "new@beta.co.ke",
                    "firstName": "New",
                    "lastName": "Person",
                    "role": "member",
                },
                headers=auth_headers(admin, beta.id),
            )
        assert known.status_code == new.status_code == 201
        assert known.json()["status"] == new.json()["status"] == "invited"
        # The existing account is told it was added (a sign-in link into
        # Beta); the new person gets a set-password link. The admin sees
        # neither.
        assert added.call_args[0][0] == "known@alpha.co.ke"
        assert "org=beta" in added.call_args[0][1]
        assert invited.call_args[0][0] == "new@beta.co.ke"
        assert "org=beta" in invited.call_args[0][1]
        membership = db.get(OrganisationMembership, (beta.id, existing.id))
        assert membership.status == "invited"
        # The account itself is untouched.
        db.refresh(existing)
        assert existing.is_active

    def test_allowed_domains(self, client, db):
        admin = _person(db, "admin@alpha.co.ke", "admin")
        client.put(
            "/api/v1/settings/security",
            json={"value": {"invitationDomains": ["alpha.co.ke"]}},
            headers=auth_headers(admin),
        )
        refused = client.post(
            "/api/v1/organisation/members",
            json={
                "email": "outsider@gmail.com",
                "firstName": "Out",
                "lastName": "Sider",
            },
            headers=auth_headers(admin),
        )
        assert refused.status_code == 422

    def test_remove_keeps_the_account_and_other_organisations(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        admin = _person(db, "admin@alpha.co.ke", "admin")
        person = _person(db, "two@alpha.co.ke")
        _join(db, person, beta.id)

        resp = client.delete(
            f"/api/v1/organisation/members/{person.id}", headers=auth_headers(admin)
        )
        assert resp.status_code == 204
        assert (
            db.get(OrganisationMembership, (FIRST_ORGANISATION_ID, person.id)) is None
        )
        assert db.get(OrganisationMembership, (beta.id, person.id)) is not None
        assert db.get(User, person.id) is not None

    def test_cannot_remove_yourself_or_the_last_admin(self, client, db):
        admin = _person(db, "admin@alpha.co.ke", "admin")
        resp = client.delete(
            f"/api/v1/organisation/members/{admin.id}", headers=auth_headers(admin)
        )
        assert resp.status_code == 403

    def test_deactivating_is_per_organisation(self, client, db):
        beta = create_organisation(db, "Beta", "beta")
        admin = _person(db, "admin@alpha.co.ke", "admin")
        person = _person(db, "two@alpha.co.ke")
        _join(db, person, beta.id)
        client.patch(
            f"/api/v1/organisation/members/{person.id}",
            json={"status": "deactivated"},
            headers=auth_headers(admin),
        )
        assert (
            client.get("/api/v1/vendors", headers=auth_headers(person)).status_code
            == 403
        )
        assert (
            client.get("/api/v1/vendors", headers=auth_headers(person, beta.id))
        ).status_code == 200


# Scheduled work


class TestJobs:
    def test_each_organisation_runs_separately(self, client, db, monkeypatch):
        from app.lib.config import settings

        monkeypatch.setattr(settings, "INTERNAL_API_SECRET", "s3cret")
        beta = create_organisation(db, "Beta", "beta")
        for organisation_id in (FIRST_ORGANISATION_ID, beta.id):
            with tenancy.organisation_scope(organisation_id, db):
                vendor = Vendor(vendor_name="Supplies")
                db.add(vendor)
                db.flush()
                from app.modules.expenses.models import Expense

                db.add(
                    Expense(
                        vendor_id=vendor.id,
                        expense_number=f"EXP-{uuid.uuid4().hex[:8]}",
                        expense_reference=f"EXP-{uuid.uuid4().hex[:6]}",
                        expense_date=date.today() - timedelta(days=40),
                        due_date=date.today() - timedelta(days=10),
                        status="pending",
                        currency="KES",
                    )
                )
                db.commit()
        resp = client.post(
            "/api/v1/expenses/internal/transition-overdue",
            headers={"X-Internal-Secret": "s3cret"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["organisations"] == {"first": 1, "beta": 1}

    def test_a_suspended_organisation_is_skipped(self, client, db, monkeypatch):
        from app.lib.config import settings

        monkeypatch.setattr(settings, "INTERNAL_API_SECRET", "s3cret")
        beta = create_organisation(db, "Beta", "beta")
        beta.status = "suspended"
        db.commit()
        resp = client.post(
            "/api/v1/invoices/internal/transition-overdue",
            headers={"X-Internal-Secret": "s3cret"},
        )
        assert set(resp.json()["organisations"]) == {"first"}


# Moving an organisation in from another deployment


@postgres_only
class TestImportOrganisation:
    def test_import_copies_records_and_merges_people(self, db):
        from scripts.import_organisation import _engine, import_organisation

        from app.common.database import Base

        source_name = f"{sa.engine.make_url(DATABASE_URL).database}_import_src"
        admin_url = sa.engine.make_url(DATABASE_URL).set(database="postgres")
        with sa.create_engine(admin_url, isolation_level="AUTOCOMMIT").connect() as c:
            c.execute(sa.text(f'DROP DATABASE IF EXISTS "{source_name}"'))
            c.execute(sa.text(f'CREATE DATABASE "{source_name}"'))
        source_url = sa.engine.make_url(DATABASE_URL).set(database=source_name)
        source = _engine(source_url)
        try:
            with source.begin() as c:
                c.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            Base.metadata.create_all(source)
            with source.begin() as c:
                c.execute(
                    sa.text(
                        "INSERT INTO owner_profiles (id, full_name, slug, vat_enabled) "
                        "VALUES (:id, 'Veripay', 'first', false)"
                    ),
                    {"id": FIRST_ORGANISATION_ID},
                )
                shared, new = uuid.uuid4(), uuid.uuid4()
                for person, email in (
                    (shared, "shared@alpha.co.ke"),
                    (new, "new@veripay.co.ke"),
                ):
                    c.execute(
                        sa.text(
                            "INSERT INTO users (id, email, first_name, last_name, "
                            "password_hash, role, is_active, created_at, updated_at) "
                            "VALUES (:id, :email, 'A', 'B', 'x', 'admin', true, now(), now())"
                        ),
                        {"id": person, "email": email},
                    )
                    c.execute(
                        sa.text(
                            "INSERT INTO organisation_memberships "
                            "(owner_profile_id, user_id, role) VALUES (:org, :id, 'admin')"
                        ),
                        {"org": FIRST_ORGANISATION_ID, "id": person},
                    )
                c.execute(
                    sa.text(
                        "INSERT INTO vendors (id, vendor_name, owner_profile_id, created_by, "
                        "created_at, updated_at) VALUES (:id, 'Acme', :org, :by, now(), now())"
                    ),
                    {"id": uuid.uuid4(), "org": FIRST_ORGANISATION_ID, "by": shared},
                )
                c.execute(
                    sa.text("INSERT INTO reference_sequences VALUES (:key, 41)"),
                    {"key": f"{FIRST_ORGANISATION_ID}:invoice_reference_gen"},
                )
            here = _person(db, "Shared@alpha.co.ke", "manager")

            manifest = import_organisation(
                source, _engine(DATABASE_URL), slug="veripay"
            )

            assert manifest["multi_tenant"] is True
            assert manifest["source_organisation_id"] == str(FIRST_ORGANISATION_ID)
            new_org = uuid.UUID(manifest["organisation_id"])
            assert _vendor_names(db, new_org) == {"Acme"}
            assert _vendor_names(db, FIRST_ORGANISATION_ID) == set()
            with tenancy.organisation_scope(new_org, db):
                assert db.query(Vendor).one().created_by == here.id
            assert db.get(OrganisationMembership, (new_org, here.id)).role == "admin"
            assert db.query(User).filter(User.email == "new@veripay.co.ke").count() == 1
            with tenancy.organisation_scope(new_org, db):
                from app.modules.invoices.service import InvoiceService

                assert InvoiceService(db)._generate_invoice_reference() == "INV-0042"
            db.rollback()
        finally:
            source.dispose()
            with sa.create_engine(
                admin_url, isolation_level="AUTOCOMMIT"
            ).connect() as c:
                c.execute(sa.text(f'DROP DATABASE IF EXISTS "{source_name}"'))
