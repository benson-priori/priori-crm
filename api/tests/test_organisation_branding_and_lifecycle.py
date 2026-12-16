"""Organisations and branding (Business Central handoff §3, §6, §7).

- Payment details (M-Pesa and bank) are an admin-only settings section,
  validated strictly, printed on invoices only, and frozen on the document
  snapshot so changing them never alters an issued invoice.
- The brand line (name on documents, tagline) is frozen the same way.
- The logo is a raster image of at most 300 KB.
- Organisation names are unique ignoring case; a Kenyan organisation's tax
  PIN must be a KRA PIN.
- An admin can add an organisation (and runs it) and remove one they run,
  never the one they are working in; removal hides it and keeps its data.
- One organisation can never read or change another's branding.
"""

import io
import uuid

import pytest
from pypdf import PdfReader

from app.common import tenancy
from app.common.pdf import DocumentPDFGenerator
from app.common.pdf_layout import payment_details_rows
from app.common.security import hash_password
from app.constants.enums import OwnerStatus, UserRole
from app.modules.auth.models import User
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import (
    FIRST_ORGANISATION_ID,
    OwnerProfile,
    OwnerProfileSnapshot,
)
from app.modules.owner.organisations import (
    MAX_ADMINISTERED_ORGANISATIONS,
    slug_from_name,
)
from app.modules.owner.service import MAX_LOGO_BYTES, OwnerService
from tests.conftest import auth_headers, create_organisation

SETTINGS = "/api/v1/settings"
OWNER = "/api/v1/owner"
ORGS = f"{OWNER}/organisations"

MPESA = {"paybill": "247247", "account": "INV 0005", "name": "Priori Tech"}
BANK = {
    "accountName": "Priori Technologies Limited",
    "accountNumber": "0102030405",
    "currency": "KES",
    "bankName": "Equity Bank",
    "branch": "Westlands",
}

# A valid 1x1 PNG.
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _user(db, email: str, role: UserRole = UserRole.ADMIN) -> User:
    user = User(
        email=email,
        password_hash=hash_password("Sup3r!Secret"),
        first_name="Test",
        last_name=role.value.title(),
        role=role.value,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _member_of(db, user: User, organisation_id, role: UserRole = UserRole.ADMIN):
    db.add(
        OrganisationMembership(
            owner_profile_id=organisation_id,
            user_id=user.id,
            role=role.value,
            status="active",
        )
    )
    db.commit()


def _save_payments(client, user, value, organisation_id=FIRST_ORGANISATION_ID):
    return client.put(
        f"{SETTINGS}/payments",
        json={"value": value},
        headers=auth_headers(user, organisation_id),
    )


def _pdf_text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


# Payment details


class TestPaymentDetails:
    def test_admin_saves_and_reads_back(self, client, db):
        admin = _user(db, "admin@mail.com")
        resp = _save_payments(client, admin, {"mpesa": MPESA, "bank": BANK})
        assert resp.status_code == 200, resp.text
        value = resp.json()["value"]
        assert value["mpesa"] == MPESA
        assert value["bank"]["accountNumber"] == "0102030405"
        assert value["bank"]["swiftCode"] is None

    @pytest.mark.parametrize("role", [UserRole.MANAGER, UserRole.MEMBER])
    def test_only_admins_may_change_where_money_is_paid(self, client, db, role):
        user = _user(db, f"{role.value}@mail.com", role)
        assert _save_payments(client, user, {"mpesa": MPESA}).status_code == 403

    @pytest.mark.parametrize(
        "value",
        [
            {"mpesa": {**MPESA, "paybill": "12"}},
            {"mpesa": {**MPESA, "paybill": "24724a"}},
            {"mpesa": {**MPESA, "account": "<script>"}},
            {"mpesa": {**MPESA, "name": 'Priori"Tech'}},
            {"bank": {**BANK, "currency": "EURO"}},
            {"bank": {**BANK, "currency": "XXX"}},
            {"bank": {**BANK, "accountNumber": "01;DROP"}},
            {"bank": {**BANK, "bankName": "  "}},
            {"bank": {**BANK, "swiftCode": "EQBL"}},
            {"bank": {**BANK, "unexpected": "field"}},
        ],
    )
    def test_invalid_values_are_refused(self, client, db, value):
        admin = _user(db, "admin@mail.com")
        assert _save_payments(client, admin, value).status_code == 422

    def test_rows_put_mpesa_first_and_name_the_bank_currency(self):
        rows = payment_details_rows(
            {
                "mpesa": {"paybill": "247247", "account": "INV 0005"},
                "bank": {
                    "account_name": "Priori",
                    "account_number": "0102",
                    "currency": "USD",
                    "bank_name": "Equity Bank",
                    "branch": "Westlands",
                },
            }
        )
        assert rows[0] == ("M-Pesa paybill", "247247")
        assert ("Bank", "Equity Bank, Westlands") in rows
        assert ("Account no.", "0102 (USD)") in rows
        assert payment_details_rows(None) == []


# Snapshots and documents


class TestDocuments:
    def _brand(self, client, admin):
        client.put(
            f"{SETTINGS}/branding",
            json={"value": {"documentName": "Priori", "tagline": "IT that works"}},
            headers=auth_headers(admin),
        )
        _save_payments(client, admin, {"mpesa": MPESA, "bank": BANK})

    def test_snapshot_freezes_brand_and_payment_details(self, client, db):
        admin = _user(db, "admin@mail.com")
        self._brand(client, admin)
        snapshot = OwnerService(db).snapshot_current()
        assert snapshot.document_name == "Priori"
        assert snapshot.tagline == "IT that works"
        assert snapshot.payment_details["mpesa"]["paybill"] == "247247"

        # Changing the account later never touches the issued snapshot.
        _save_payments(
            client, admin, {"mpesa": {**MPESA, "paybill": "999999"}, "bank": BANK}
        )
        db.expire_all()
        frozen = db.get(OwnerProfileSnapshot, snapshot.id)
        assert frozen.payment_details["mpesa"]["paybill"] == "247247"
        newer = OwnerService(db).snapshot_current()
        assert newer.id != snapshot.id
        assert newer.payment_details["mpesa"]["paybill"] == "999999"

    def test_unchanged_profile_reuses_its_snapshot(self, client, db):
        admin = _user(db, "admin@mail.com")
        self._brand(client, admin)
        first = OwnerService(db).snapshot_current()
        assert OwnerService(db).snapshot_current().id == first.id

    def test_invoice_prints_payment_details_and_quote_does_not(self, client, db):
        from datetime import date
        from decimal import Decimal
        from types import SimpleNamespace

        admin = _user(db, "admin@mail.com")
        self._brand(client, admin)
        owner = OwnerService(db).owner_info(OwnerService(db).current_profile())
        doc = SimpleNamespace(
            invoice_reference="IN-0001",
            invoice_number="INV-1",
            quote_reference="QT-0001",
            quote_number="QT-1",
            customer=SimpleNamespace(display_name="Acme", address=None),
            transaction_date=date(2026, 12, 1),
            due_date=date(2026, 12, 31),
            currency="KES",
            line_items=[],
            subtotal=Decimal("100.00"),
            discount_type=None,
            discount_amount=None,
            discount_percentage=None,
            tax_total=Decimal("0.00"),
            total_due=Decimal("100.00"),
            notes=None,
        )
        invoice = _pdf_text(DocumentPDFGenerator().generate_invoice_pdf(doc, owner))
        quote = _pdf_text(DocumentPDFGenerator().generate_quote_pdf(doc, owner))
        assert "Payment Information" in invoice and "247247" in invoice
        assert "IT that works" in invoice
        assert "Payment Information" not in quote and "247247" not in quote


# Logo


class TestLogo:
    def _upload(self, client, admin, name, content, mime):
        return client.put(
            f"{OWNER}/logo",
            files={"file": (name, io.BytesIO(content), mime)},
            headers=auth_headers(admin),
        )

    def test_png_logo_is_accepted(self, client, db):
        admin = _user(db, "admin@mail.com")
        resp = self._upload(client, admin, "logo.png", PNG_1PX, "image/png")
        assert resp.status_code == 200, resp.text
        assert resp.json()["hasLogo"] is True

    def test_logo_over_300_kb_is_refused(self, client, db):
        admin = _user(db, "admin@mail.com")
        big = PNG_1PX + b"\0" * MAX_LOGO_BYTES
        resp = self._upload(client, admin, "logo.png", big, "image/png")
        assert resp.status_code == 422
        assert "300 KB" in resp.json()["error"]

    def test_non_image_logo_is_refused(self, client, db):
        admin = _user(db, "admin@mail.com")
        resp = self._upload(
            client, admin, "logo.pdf", b"%PDF-1.4\n%%EOF", "application/pdf"
        )
        assert resp.status_code == 422


# Organisation details


class TestOrganisationDetails:
    def _put(self, client, admin, **fields):
        return client.put(
            OWNER,
            json={"fullName": "Priori Technologies", **fields},
            headers=auth_headers(admin),
        )

    def test_kra_pin_is_required_format_in_kenya(self, client, db):
        admin = _user(db, "admin@mail.com")
        assert self._put(client, admin, taxPin="12345").status_code == 422
        resp = self._put(client, admin, taxPin="p051234567q")
        assert resp.status_code == 200, resp.text
        assert resp.json()["taxPin"] == "P051234567Q"

    def test_name_clash_ignoring_case_is_refused(self, client, db):
        admin = _user(db, "admin@mail.com")
        create_organisation(db, "TailorFit Uniforms", "tailorfit")
        resp = client.put(
            OWNER, json={"fullName": "tailorfit uniforms"}, headers=auth_headers(admin)
        )
        assert resp.status_code == 409

    def test_keeping_your_own_name_is_fine(self, client, db):
        admin = _user(db, "admin@mail.com")
        assert self._put(client, admin).status_code == 200
        assert self._put(client, admin).status_code == 200


# Adding and removing organisations


class TestAddOrganisation:
    def test_admin_adds_an_empty_organisation_they_run(self, client, db):
        admin = _user(db, "admin@mail.com")
        resp = client.post(
            ORGS, json={"name": "TailorFit Uniforms"}, headers=auth_headers(admin)
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["slug"] == "tailorfit-uniforms"
        assert body["role"] == "admin"
        membership = db.get(OrganisationMembership, (uuid.UUID(body["id"]), admin.id))
        assert membership.role == "admin" and membership.status == "active"

    @pytest.mark.parametrize("role", [UserRole.MANAGER, UserRole.MEMBER])
    def test_non_admins_cannot_add(self, client, db, role):
        user = _user(db, f"{role.value}@mail.com", role)
        resp = client.post(
            ORGS, json={"name": "Side Hustle"}, headers=auth_headers(user)
        )
        assert resp.status_code == 403

    def test_duplicate_name_ignoring_case_is_refused(self, client, db):
        admin = _user(db, "admin@mail.com")
        create_organisation(db, "TailorFit Uniforms", "tailorfit")
        resp = client.post(
            ORGS, json={"name": "TAILORFIT UNIFORMS"}, headers=auth_headers(admin)
        )
        assert resp.status_code == 409

    def test_slug_is_made_unique(self, db):
        create_organisation(db, "Acme", "acme")
        assert slug_from_name(db, "ACME!!") == "acme-2"

    def test_limit_on_organisations_one_person_runs(self, client, db, own_memberships):
        admin = _user(db, "admin@mail.com")
        _member_of(db, admin, FIRST_ORGANISATION_ID)
        for n in range(MAX_ADMINISTERED_ORGANISATIONS - 1):
            org = create_organisation(db, f"Org {n}", f"org-{n}")
            _member_of(db, admin, org.id)
        resp = client.post(
            ORGS, json={"name": "One Too Many"}, headers=auth_headers(admin)
        )
        assert resp.status_code == 422


# Listing the organisations you run


class TestListOrganisations:
    def test_details_of_each_organisation_the_admin_runs(
        self, client, db, own_memberships
    ):
        admin = _user(db, "admin@mail.com")
        _member_of(db, admin, FIRST_ORGANISATION_ID)
        other = create_organisation(db, "AAA Uniforms", "aaa-uniforms")
        other.city, other.tax_pin = "Nakuru", "P051234567X"
        db.commit()
        _member_of(db, admin, other.id)
        saved = client.put(
            f"{SETTINGS}/colours",
            json={"value": {"documentHeader": "#1f3a5f"}},
            headers=auth_headers(admin, other.id),
        )
        assert saved.status_code == 200, saved.text

        resp = client.get(ORGS, headers=auth_headers(admin))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        # By name, whichever organisation the request acts in.
        assert [o["id"] for o in body] == [str(other.id), str(FIRST_ORGANISATION_ID)]
        assert body[0]["city"] == "Nakuru"
        assert body[0]["taxPin"] == "P051234567X"
        assert body[0]["primaryColour"] == "#1f3a5f"
        # Unset document colours are the ones documents fall back to.
        assert body[0]["accentColour"] == body[1]["accentColour"]
        assert body[1]["primaryColour"] != "#1f3a5f"
        assert body[0]["hasLogo"] is False

    def test_leaves_out_every_organisation_the_caller_does_not_run(
        self, client, db, own_memberships
    ):
        admin = _user(db, "admin@mail.com")
        _member_of(db, admin, FIRST_ORGANISATION_ID)
        create_organisation(db, "Stranger", "stranger")
        member_only = create_organisation(db, "Member Only", "member-only")
        _member_of(db, admin, member_only.id, UserRole.MEMBER)
        manager_only = create_organisation(db, "Manager Only", "manager-only")
        _member_of(db, admin, manager_only.id, UserRole.MANAGER)
        removed = create_organisation(db, "Removed", "removed")
        _member_of(db, admin, removed.id)
        removed.status = OwnerStatus.REMOVED.value
        left = create_organisation(db, "Left", "left")
        _member_of(db, admin, left.id)
        db.get(OrganisationMembership, (left.id, admin.id)).status = "deactivated"
        db.commit()

        body = client.get(ORGS, headers=auth_headers(admin)).json()
        assert [o["id"] for o in body] == [str(FIRST_ORGANISATION_ID)]

    @pytest.mark.parametrize("role", [UserRole.MANAGER, UserRole.MEMBER])
    def test_non_admins_are_refused(self, client, db, role):
        user = _user(db, f"{role.value}@mail.com", role)
        headers = auth_headers(user)
        assert client.get(ORGS, headers=headers).status_code == 403
        logo = client.get(f"{ORGS}/{FIRST_ORGANISATION_ID}/logo", headers=headers)
        assert logo.status_code == 403

    def test_logo_only_of_organisations_the_caller_runs(
        self, client, db, own_memberships
    ):
        admin = _user(db, "admin@mail.com")
        _member_of(db, admin, FIRST_ORGANISATION_ID)
        other = create_organisation(db, "TailorFit Uniforms", "tailorfit")
        other_admin = _user(db, "other@mail.com")
        _member_of(db, other_admin, other.id)
        uploaded = client.put(
            f"{OWNER}/logo",
            files={"file": ("logo.png", io.BytesIO(PNG_1PX), "image/png")},
            headers=auth_headers(other_admin, other.id),
        )
        assert uploaded.status_code == 200, uploaded.text
        url = f"{ORGS}/{other.id}/logo"

        assert client.get(url, headers=auth_headers(admin)).status_code == 404
        _member_of(db, admin, other.id, UserRole.MEMBER)
        assert client.get(url, headers=auth_headers(admin)).status_code == 404

        db.get(OrganisationMembership, (other.id, admin.id)).role = "admin"
        db.commit()
        resp = client.get(url, headers=auth_headers(admin))
        assert resp.status_code == 200
        assert resp.content == PNG_1PX
        # The caller's own organisation still has none.
        own = client.get(
            f"{ORGS}/{FIRST_ORGANISATION_ID}/logo", headers=auth_headers(admin)
        )
        assert own.status_code == 404


class TestRemoveOrganisation:
    def test_admin_removes_another_organisation_they_run(
        self, client, db, own_memberships
    ):
        admin = _user(db, "admin@mail.com")
        _member_of(db, admin, FIRST_ORGANISATION_ID)
        other = create_organisation(db, "TailorFit Uniforms", "tailorfit")
        _member_of(db, admin, other.id)

        resp = client.delete(f"{ORGS}/{other.id}", headers=auth_headers(admin))
        assert resp.status_code == 204, resp.text
        db.expire_all()
        assert db.get(OwnerProfile, other.id).status == OwnerStatus.REMOVED.value
        # Gone from the switcher, and its name is free again.
        context = client.get("/api/v1/me/context", headers=auth_headers(admin)).json()
        assert other.id not in {o["id"] for o in context["organisations"]}
        resp = client.post(
            ORGS, json={"name": "TailorFit Uniforms"}, headers=auth_headers(admin)
        )
        assert resp.status_code == 201

    def test_cannot_remove_the_organisation_you_work_in(self, client, db):
        admin = _user(db, "admin@mail.com")
        resp = client.delete(
            f"{ORGS}/{FIRST_ORGANISATION_ID}", headers=auth_headers(admin)
        )
        assert resp.status_code == 409

    def test_cannot_remove_an_organisation_you_do_not_belong_to(self, client, db):
        admin = _user(db, "admin@mail.com")
        stranger = create_organisation(db, "Someone Else", "someone-else")
        resp = client.delete(f"{ORGS}/{stranger.id}", headers=auth_headers(admin))
        assert resp.status_code == 404
        db.expire_all()
        assert db.get(OwnerProfile, stranger.id).status == OwnerStatus.ACTIVE.value

    def test_must_be_admin_of_the_target(self, client, db, own_memberships):
        admin = _user(db, "admin@mail.com")
        _member_of(db, admin, FIRST_ORGANISATION_ID)
        other = create_organisation(db, "TailorFit Uniforms", "tailorfit")
        _member_of(db, admin, other.id, UserRole.MEMBER)
        resp = client.delete(f"{ORGS}/{other.id}", headers=auth_headers(admin))
        assert resp.status_code == 403

    def test_tokens_for_a_removed_organisation_stop_working(
        self, client, db, own_memberships
    ):
        admin = _user(db, "admin@mail.com")
        _member_of(db, admin, FIRST_ORGANISATION_ID)
        other = create_organisation(db, "TailorFit Uniforms", "tailorfit")
        _member_of(db, admin, other.id)
        client.delete(f"{ORGS}/{other.id}", headers=auth_headers(admin))
        resp = client.get(OWNER, headers=auth_headers(admin, other.id))
        assert resp.status_code in (401, 403)


# Tenant isolation


class TestIsolation:
    def test_one_organisation_never_sees_or_changes_anothers_branding(
        self, client, db, own_memberships
    ):
        first_admin = _user(db, "first@mail.com")
        _member_of(db, first_admin, FIRST_ORGANISATION_ID)
        other = create_organisation(db, "TailorFit Uniforms", "tailorfit")
        other_admin = _user(db, "other@mail.com")
        _member_of(db, other_admin, other.id)

        assert (
            _save_payments(client, other_admin, {"mpesa": MPESA}, other.id).status_code
            == 200
        )

        # The first organisation's admin reads only its own (empty) details,
        payments = {
            s["key"]: s
            for s in client.get(SETTINGS, headers=auth_headers(first_admin)).json()[
                "sections"
            ]
        }["payments"]
        assert payments["value"]["mpesa"] is None
        # cannot act in the other organisation with its own token,
        resp = _save_payments(
            client, first_admin, {"mpesa": {**MPESA, "paybill": "111111"}}, other.id
        )
        assert resp.status_code in (401, 403)
        # and the other organisation's details are untouched.
        with tenancy.organisation_scope(other.id, db):
            from app.modules.settings import cache

            cache.invalidate()
            assert cache.load(db, other.id).payments.mpesa.paybill == "247247"
