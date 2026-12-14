"""Organisation settings, the session context and the settings version.

Pins docs/plans/organisation-settings-preferences-switcher.md (phase 1):

- every section resolves to today's behaviour until someone changes it;
- only the section's roles may change it, and invalid values are refused
  field by field;
- a save records history, bumps the settings version (sent back as
  X-Settings-Version) and a save that changes nothing records nothing;
- the organisation's time zone decides "today";
- PDFs and Excel read the organisation's formats, and an issued document
  keeps the look it was issued with.
"""

from datetime import UTC, date, datetime

from app.common.document_format import (
    DocumentFormat,
    currency_label,
    excel_date_format,
    format_document_date,
    use_document_format,
)
from app.common.reporting_time import reporting_date
from app.common.security import create_access_token, hash_password
from app.constants.enums import UserRole
from app.modules.auth.models import User
from app.modules.owner.service import OwnerService
from app.modules.settings import cache
from app.modules.settings.models import OrganisationSetting, OrganisationSettingsHistory

SETTINGS = "/api/v1/settings"


def _seed_user(db, email: str, role: UserRole) -> User:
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


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def _sections(body: dict) -> dict:
    return {section["key"]: section for section in body["sections"]}


class TestReading:
    def test_defaults_reproduce_todays_behaviour(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        resp = client.get(SETTINGS, headers=_auth(admin))
        assert resp.status_code == 200
        sections = _sections(resp.json())
        assert set(sections) == {
            "branding",
            "colours",
            "payments",
            "locale",
            "money",
            "documents",
            "sales_desk",
            "security",
        }
        # App colours unchanged; documents default to the brand palette of
        # the Business Central handoff (§3).
        assert sections["colours"]["value"] == {
            "primary": "#912b90",
            "secondary": "#2c1a54",
            "accent": "#3ab3e5",
            "documentHeader": "#4a1468",
            "documentAccent": "#c0359e",
        }
        assert sections["payments"]["value"] == {"mpesa": None, "bank": None}
        assert sections["locale"]["value"]["locale"] == "en-KE"
        assert sections["locale"]["value"]["timeZone"] == "Africa/Nairobi"
        assert sections["locale"]["value"]["dateStyle"] == "default"
        assert all(s["canEdit"] for s in sections.values())

    def test_manager_reads_but_cannot_edit(self, client, db):
        manager = _seed_user(db, "manager@mail.com", UserRole.MANAGER)
        resp = client.get(SETTINGS, headers=_auth(manager))
        assert resp.status_code == 200
        editable = {s["key"] for s in resp.json()["sections"] if s["canEdit"]}
        assert not editable & {"branding", "colours", "locale"}
        resp = client.put(
            f"{SETTINGS}/colours",
            json={"value": {"primary": "#0b5394"}},
            headers=_auth(manager),
        )
        assert resp.status_code == 403

    def test_member_cannot_read_settings(self, client, db):
        member = _seed_user(db, "member@mail.com", UserRole.MEMBER)
        assert client.get(SETTINGS, headers=_auth(member)).status_code == 403

    def test_unknown_section_is_404(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        resp = client.put(f"{SETTINGS}/nope", json={"value": {}}, headers=_auth(admin))
        assert resp.status_code == 404


class TestSaving:
    def test_save_records_history_and_moves_the_version(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        before = client.get(SETTINGS, headers=_auth(admin))
        version = before.json()["settingsVersion"]
        assert before.headers["X-Settings-Version"] == str(version)

        resp = client.put(
            f"{SETTINGS}/colours",
            json={"value": {"primary": "#0B5394"}, "note": "New brand"},
            headers=_auth(admin),
        )
        assert resp.status_code == 200
        assert resp.json()["value"]["primary"] == "#0b5394"
        assert resp.headers["X-Settings-Version"] == str(version + 1)

        # Only the changed field is stored; everything else stays default.
        row = db.get(
            OrganisationSetting, (OwnerService(db).current_profile().id, "colours")
        )
        assert row.value == {"primary": "#0b5394"}

        history = db.query(OrganisationSettingsHistory).all()
        assert len(history) == 1
        assert history[0].section == "colours"
        assert history[0].before == {"primary": "#912b90"}
        assert history[0].after == {"primary": "#0b5394"}
        assert history[0].note == "New brand"
        assert history[0].actor_id == admin.id

        after = client.get(SETTINGS, headers=_auth(admin))
        assert after.headers["X-Settings-Version"] == str(version + 1)

    def test_saving_the_same_values_records_nothing(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        version = client.get(SETTINGS, headers=_auth(admin)).json()["settingsVersion"]
        resp = client.put(
            f"{SETTINGS}/locale",
            json={"value": {"locale": "en-KE"}},
            headers=_auth(admin),
        )
        assert resp.status_code == 200
        assert (
            client.get(SETTINGS, headers=_auth(admin)).json()["settingsVersion"]
            == version
        )
        assert db.query(OrganisationSettingsHistory).count() == 0

    def test_back_to_defaults_removes_the_stored_row(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        client.put(
            f"{SETTINGS}/colours",
            json={"value": {"primary": "#0b5394"}},
            headers=_auth(admin),
        )
        client.put(
            f"{SETTINGS}/colours",
            json={"value": {"primary": "#912b90"}},
            headers=_auth(admin),
        )
        assert db.query(OrganisationSetting).count() == 0
        assert db.query(OrganisationSettingsHistory).count() == 2

    def test_invalid_values_name_their_field(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        resp = client.put(
            f"{SETTINGS}/colours",
            json={"value": {"primary": "#eeeeee"}},
            headers=_auth(admin),
        )
        assert resp.status_code == 422
        errors = resp.json()["details"]["errors"]
        assert errors[0]["field"] == "value.primary"
        assert "too light" in errors[0]["message"]

        resp = client.put(
            f"{SETTINGS}/locale",
            json={"value": {"timeZone": "Mars/Olympus"}},
            headers=_auth(admin),
        )
        assert resp.status_code == 422
        assert resp.json()["details"]["errors"][0]["field"] == "value.timeZone"

    def test_unknown_fields_are_refused(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        resp = client.put(
            f"{SETTINGS}/branding",
            json={"value": {"primaryColour": "#0b5394"}},
            headers=_auth(admin),
        )
        assert resp.status_code == 422

    def test_profile_changes_join_the_history(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        resp = client.put(
            "/api/v1/owner", json={"fullName": "Acme Ltd"}, headers=_auth(admin)
        )
        assert resp.status_code == 200
        resp = client.put(
            f"{SETTINGS}/documents",
            json={"value": {"purchaseOrderMessage": "Hello"}},
            headers=_auth(admin),
        )
        assert resp.status_code == 200
        sections = {h.section for h in db.query(OrganisationSettingsHistory)}
        assert sections == {"organisation", "documents"}

        history = client.get(f"{SETTINGS}/history", headers=_auth(admin))
        assert history.status_code == 200
        titles = {item["sectionTitle"] for item in history.json()["items"]}
        assert titles == {"Organisation profile", "Documents"}
        assert history.json()["items"][0]["actor"]["name"] == "Test Admin"


class TestAppIcon:
    @staticmethod
    def _image(kind: str) -> bytes:
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (32, 32), (11, 83, 148)).save(buf, format=kind)
        return buf.getvalue()

    @staticmethod
    def _isolated_storage(tmp_path, monkeypatch) -> None:
        """Keep uploaded icons in the test's own folder."""
        import app.modules.owner.service as owner_service
        from app.lib.storage import StorageService

        monkeypatch.setattr(
            owner_service, "storage_service", StorageService(base_dir=str(tmp_path))
        )

    def test_upload_serve_and_remove(self, client, db, tmp_path, monkeypatch):
        self._isolated_storage(tmp_path, monkeypatch)
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        member = _seed_user(db, "member@mail.com", UserRole.MEMBER)

        resp = client.put(
            f"{SETTINGS}/branding/icon",
            files={"file": ("icon.png", self._image("PNG"), "image/png")},
            headers=_auth(admin),
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["hasIcon"] is True

        served = client.get(f"{SETTINGS}/branding/icon", headers=_auth(member))
        assert served.status_code == 200
        assert served.headers["content-type"] == "image/png"
        assert served.content.startswith(b"\x89PNG")

        context = client.get("/api/v1/me/context", headers=_auth(member)).json()
        assert context["organisation"]["hasIcon"] is True
        sections = {h.section for h in db.query(OrganisationSettingsHistory)}
        assert "icon" in sections

        resp = client.delete(f"{SETTINGS}/branding/icon", headers=_auth(admin))
        assert resp.status_code == 200
        assert resp.json()["hasIcon"] is False
        assert (
            client.get(f"{SETTINGS}/branding/icon", headers=_auth(member)).status_code
            == 404
        )

    def test_only_raster_icons_by_admins(self, client, db, tmp_path, monkeypatch):
        self._isolated_storage(tmp_path, monkeypatch)
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        manager = _seed_user(db, "manager@mail.com", UserRole.MANAGER)

        resp = client.put(
            f"{SETTINGS}/branding/icon",
            files={"file": ("icon.gif", self._image("GIF"), "image/gif")},
            headers=_auth(admin),
        )
        assert resp.status_code == 422

        resp = client.put(
            f"{SETTINGS}/branding/icon",
            files={"file": ("icon.png", self._image("PNG"), "image/png")},
            headers=_auth(manager),
        )
        assert resp.status_code == 403


class TestSessionContext:
    def test_context_carries_everything_a_screen_needs(self, client, db):
        member = _seed_user(db, "member@mail.com", UserRole.MEMBER)
        resp = client.get("/api/v1/me/context", headers=_auth(member))
        assert resp.status_code == 200
        body = resp.json()
        assert body["user"]["role"] == "member"
        assert body["organisation"]["displayName"] == body["organisation"]["name"]
        assert body["colours"]["primary"] == "#912b90"
        assert body["locale"]["dateStyle"] == "default"
        assert body["screen"] == {
            "locale": "en-KE",
            "timeZone": "Africa/Nairobi",
            "clock": "locale",
            "firstDayOfWeek": "sunday",
        }
        assert body["organisation"]["slug"] == "first"
        assert [o["slug"] for o in body["organisations"]] == ["first"]
        assert body["preferences"]["rowsPerPage"] == 10
        assert "customers" in body["enabledModules"]
        assert resp.headers["X-Settings-Version"] == str(body["settingsVersion"])

    def test_display_name_follows_branding(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        client.put(
            f"{SETTINGS}/branding",
            json={"value": {"displayName": "Acme"}},
            headers=_auth(admin),
        )
        body = client.get("/api/v1/me/context", headers=_auth(admin)).json()
        assert body["organisation"]["displayName"] == "Acme"

    def test_unauthenticated_responses_carry_no_version(self, client):
        resp = client.get("/api/v1/health")
        assert "X-Settings-Version" not in resp.headers


class TestTimeZone:
    def test_organisation_time_zone_decides_today(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        instant = datetime(2026, 7, 21, 20, 30, tzinfo=UTC)
        cache.invalidate()
        assert reporting_date(instant) == date(2026, 7, 21)  # Nairobi, 23:30

        resp = client.put(
            f"{SETTINGS}/locale",
            json={"value": {"timeZone": "Pacific/Kiritimati"}},
            headers=_auth(admin),
        )
        assert resp.status_code == 200
        client.get(SETTINGS, headers=_auth(admin))  # any request refreshes the cache
        assert reporting_date(instant) == date(2026, 7, 22)  # UTC+14


class TestDocumentFormat:
    def test_defaults_keep_each_call_sites_format(self):
        with use_document_format(DocumentFormat()):
            assert format_document_date(date(2026, 9, 5), "%b %d, %Y") == "Sep 05, 2026"
            assert currency_label("KES", {"KES": "Ksh"}) == "Ksh"
            assert excel_date_format("DD MMM YYYY") == "DD MMM YYYY"

    def test_chosen_styles_apply_everywhere(self):
        fmt = DocumentFormat(date_style="numeric", currency_display="code")
        with use_document_format(fmt):
            assert format_document_date(date(2026, 9, 5), "%b %d, %Y") == "05/09/2026"
            assert format_document_date(None, "%b %d, %Y") == "—"
            assert currency_label("KES", {"KES": "Ksh"}) == "KES"
            assert currency_label("usd", {"USD": "$"}) == "USD"
            assert excel_date_format("DD MMM YYYY") == "DD/MM/YYYY"

    def test_live_settings_feed_documents(self, client, db):
        admin = _seed_user(db, "admin@mail.com", UserRole.ADMIN)
        client.put(
            f"{SETTINGS}/locale",
            json={"value": {"dateStyle": "iso", "currencyDisplay": "symbol"}},
            headers=_auth(admin),
        )
        client.put(
            f"{SETTINGS}/colours",
            json={"value": {"secondary": "#0b5394"}},
            headers=_auth(admin),
        )
        cache.load(db)
        assert format_document_date(date(2026, 9, 5), "%b %d, %Y") == "2026-09-05"
        assert currency_label("KES", {"KES": "KES"}) == "Ksh"

        snapshot = OwnerService(db).snapshot_current()
        assert snapshot.date_style == "iso"
        assert snapshot.currency_display == "symbol"
        assert snapshot.header_colour == "#0b5394"
        assert snapshot.accent_colour is None

    def test_invoice_pdf_follows_the_document_format(self):
        """A real invoice PDF writes dates and currency the chosen way."""
        import io
        from decimal import Decimal
        from types import SimpleNamespace

        from pypdf import PdfReader

        from app.common.pdf import DocumentPDFGenerator
        from app.modules.owner.schemas import OwnerInfo

        invoice = SimpleNamespace(
            invoice_reference="IN-0001",
            invoice_number="INV-20260609-001",
            customer=SimpleNamespace(display_name="Acme Ltd"),
            transaction_date=date(2026, 6, 9),
            due_date=date(2026, 7, 9),
            currency="KES",
            line_items=[
                SimpleNamespace(
                    line_number=1,
                    item_name="Consulting",
                    description="Advisory services",
                    quantity=Decimal("2"),
                    unit_price=Decimal("100.00"),
                    tax_type="VAT16",
                    line_total=Decimal("200.00"),
                )
            ],
            subtotal=Decimal("200.00"),
            discount_type=None,
            discount_amount=None,
            discount_percentage=None,
            tax_total=Decimal("32.00"),
            total_due=Decimal("232.00"),
            amount_paid=Decimal("0.00"),
            balance_due=Decimal("232.00"),
            notes=None,
        )

        def render(fmt: DocumentFormat) -> str:
            with use_document_format(fmt):
                pdf = DocumentPDFGenerator().generate_invoice_pdf(
                    invoice, owner=OwnerInfo(full_name="Acme Supplies")
                )
            return "".join(
                page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages
            )

        original = render(DocumentFormat())
        assert "09 Jun 2026" in original
        assert "Ksh" in original

        chosen = render(
            DocumentFormat(
                date_style="iso",
                currency_display="code",
                header_colour="#0b5394",
                accent_colour="#0b5394",
            )
        )
        assert "2026-06-09" in chosen
        assert "09 Jun 2026" not in chosen
        assert "KES" in chosen and "Ksh" not in chosen

    def test_untouched_organisation_snapshots_keep_the_original_look(self, db):
        snapshot = OwnerService(db).snapshot_current()
        assert snapshot.date_style is None
        assert snapshot.currency_display is None
        assert snapshot.header_colour is None
        assert DocumentFormat.from_snapshot(snapshot) == DocumentFormat()
