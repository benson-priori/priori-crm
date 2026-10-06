"""How the rest of the application uses the catalogue.

Quotes and invoices record the product a line was priced from (and keep
their own name and price), the deal desk prices from the products table, the
price list and nurture read the same table, and the module boundary holds:
other modules reach products only through ``catalogue.py``.
"""

import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import configure_mappers

from app.common import tenancy
from app.common.dependencies import get_current_user
from app.common.exceptions import BadRequestException
from app.common.financial import build_line_items
from app.common.fx import units_per_usd
from app.common.reporting_time import reporting_date
from app.constants.enums import BillingPeriod, CustomerType, TaxType, UserRole
from app.main import app
from app.modules.auth.models import User
from app.modules.customers.models import CustomerBillingProfile
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import CustomerService
from app.modules.deals.quotes_integration import DealQuoteService
from app.modules.deals.schemas import (
    DealCreate,
    DealQuoteCreateRequest,
    DealQuoteLineInput,
)
from app.modules.deals.service import DealService
from app.modules.expenses.models import ExpenseLineItem
from app.modules.invoices.models import InvoiceLineItem
from app.modules.invoices.service import InvoiceService
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.products import catalogue
from app.modules.products.models import Product
from app.modules.purchase_orders.models import PurchaseOrderLineItem
from app.modules.quotes.models import QuoteLineItem
from app.modules.quotes.schemas import QuoteCreate, QuoteUpdate
from app.modules.quotes.service import QuoteService
from tests.conftest import (
    DESIGN_CATALOGUE,
    create_organisation,
    seed_design_catalogue,
)

APP_ROOT = Path(__file__).resolve().parents[1] / "app"


def _customer(db):
    return CustomerService(db).create(
        CustomerCreate(
            customer_type=CustomerType.BUSINESS,
            company_name="Baraka Logistics",
            first_name="Alice",
            last_name="Wanjiru",
            email=f"{uuid4().hex[:10]}@baraka.co.ke",
            phone="+254720114220",
            country="KE",
        )
    )


def _line(product_id=None, name="Basic plan", price="6.00") -> dict:
    return {
        "item_name": name,
        "description": "Per seat per month",
        "quantity": Decimal("2"),
        "unit_price": Decimal(price),
        "tax_type": TaxType.VAT_16,
        "product_id": product_id,
    }


def make_quote(db, product_id=None, customer=None, lines=None):
    """A draft quote whose single line may name a catalogue product."""
    customer = customer or _customer(db)
    return QuoteService(db).create(
        QuoteCreate(
            customer_id=customer.id,
            transaction_date=reporting_date(),
            due_date=reporting_date() + timedelta(days=14),
            line_items=lines or [_line(product_id)],
        )
    )


def _product(db, name, price="5.00", position=1, status="active", org=None):
    with tenancy.organisation_scope(org or FIRST_ORGANISATION_ID, db):
        product = Product(
            name=name,
            usd_per_seat_month=Decimal(price),
            position=position,
            status=status,
        )
        db.add(product)
        db.commit()
        db.refresh(product)
    return product


def _owner(db) -> User:
    user = User(
        email=f"{uuid4().hex[:10]}@sales.test",
        password_hash="x",
        first_name="Tabitha",
        last_name="Kimani",
        role=UserRole.MEMBER,
    )
    db.add(user)
    db.flush()
    return user


def _deal(db, owner, customer, **overrides):
    data = dict(
        customer_id=customer.id,
        owner_id=owner.id,
        product="Microsoft 365 Business Premium",
        seats=45,
        value=Decimal("11880.00"),
        currency="USD",
    )
    data.update(overrides)
    return DealService(db, current_user=owner).create(
        DealCreate(**data), user_id=owner.id
    )


@pytest.fixture
def actor():
    identity = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
    app.dependency_overrides[get_current_user] = lambda: identity
    yield identity
    app.dependency_overrides.pop(get_current_user, None)


def _sync_profiles(db, customer_id):
    db.query(CustomerBillingProfile).filter(
        CustomerBillingProfile.customer_id == customer_id
    ).update({"synced": True})
    db.flush()


# Quotes and invoices record the product a line was priced from


class TestQuoteLines:
    def test_create_stores_the_product_on_the_line(self, db):
        product = _product(db, "Basic plan")
        quote = make_quote(db, product.id)
        assert [line.product_id for line in quote.line_items] == [product.id]

    def test_a_free_text_line_has_no_product(self, db):
        quote = make_quote(db)
        assert quote.line_items[0].product_id is None

    def test_an_unknown_product_is_a_400_on_line_items(self, db):
        with pytest.raises(BadRequestException) as caught:
            make_quote(db, uuid4())
        assert caught.value.extra["field"] == "line_items"

    def test_another_organisations_product_is_unknown(self, db):
        beta = create_organisation(db, "Beta", "beta")
        theirs = _product(db, "Beta plan", org=beta.id)
        with pytest.raises(BadRequestException):
            make_quote(db, theirs.id)

    def test_the_database_refuses_a_cross_organisation_link_on_its_own(self, db):
        beta = create_organisation(db, "Beta", "beta")
        theirs = _product(db, "Beta plan", org=beta.id)
        quote = make_quote(db)
        with pytest.raises(sa.exc.IntegrityError):
            db.execute(
                sa.text(
                    "UPDATE quote_line_items SET product_id = :p WHERE quote_id = :q"
                ),
                {"p": theirs.id, "q": quote.id},
            )
        db.rollback()

    def test_update_keeps_a_product_sent_again_and_validates_it(self, db):
        product = _product(db, "Basic plan")
        quote = make_quote(db, product.id)
        svc = QuoteService(db)
        updated = svc.update(
            quote.id,
            QuoteUpdate(line_items=[_line(product.id, price="7.00")]),
            expected_version=quote.version,
        )
        db.expire_all()  # lines were replaced by a bulk delete + insert
        assert updated.line_items[0].product_id == product.id
        assert updated.line_items[0].unit_price == Decimal("7.00")
        with pytest.raises(BadRequestException):
            svc.update(
                quote.id,
                QuoteUpdate(line_items=[_line(uuid4())]),
                expected_version=updated.version,
            )

    def test_update_without_a_product_unlinks_the_line(self, db):
        product = _product(db, "Basic plan")
        quote = make_quote(db, product.id)
        updated = QuoteService(db).update(
            quote.id,
            QuoteUpdate(line_items=[_line(None)]),
            expected_version=quote.version,
        )
        db.expire_all()
        assert updated.line_items[0].product_id is None

    def test_a_product_change_never_alters_a_quote(self, db):
        product = _product(db, "Basic plan", "6.00")
        quote = make_quote(db, product.id)
        product.usd_per_seat_month = Decimal("99.00")
        product.name = "Renamed"
        db.commit()
        db.refresh(quote)
        line = quote.line_items[0]
        assert (line.item_name, line.unit_price) == ("Basic plan", Decimal("6.00"))

    def test_a_deactivated_product_stays_on_its_documents(self, db):
        product = _product(db, "Basic plan")
        quote = make_quote(db, product.id)
        product.status = "inactive"
        db.commit()
        db.refresh(quote)
        assert quote.line_items[0].product_id == product.id

    def test_the_api_returns_the_product_id_on_lines(self, client, db, actor):
        product = _product(db, "Basic plan")
        quote = make_quote(db, product.id)
        body = client.get(f"/api/v1/quotes/{quote.id}").json()
        assert body["line_items"][0]["product_id"] == str(product.id)

    def test_the_api_accepts_product_id_in_camel_case(self, client, db, actor):
        product = _product(db, "Basic plan")
        customer = _customer(db)
        resp = client.post(
            "/api/v1/quotes",
            json={
                "customerId": str(customer.id),
                "transactionDate": reporting_date().isoformat(),
                "dueDate": (reporting_date() + timedelta(days=7)).isoformat(),
                "lineItems": [
                    {
                        "itemName": "Basic plan",
                        "description": "d",
                        "quantity": "1",
                        "unitPrice": "6.00",
                        "taxType": "vat_16",
                        "productId": str(product.id),
                    }
                ],
            },
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["line_items"][0]["product_id"] == str(product.id)


    def test_the_api_keeps_a_product_sent_on_update_and_clears_it_when_omitted(
        self, client, db, actor
    ):
        """The contract the web editor relies on: update replaces the lines, so
        a line keeps its product only when the request sends ``productId``."""
        product = _product(db, "Basic plan")
        quote = make_quote(db, product.id)

        def put(version, product_id):
            line = {
                "itemName": "Basic plan",
                "description": "d",
                "quantity": "1",
                "unitPrice": "6.00",
                "taxType": "vat_16",
            }
            if product_id:
                line["productId"] = str(product_id)
            return client.put(
                f"/api/v1/quotes/{quote.id}",
                params={"expected_version": version},
                json={"lineItems": [line]},
            )

        kept = put(quote.version, product.id)
        assert kept.status_code == 200, kept.text
        assert kept.json()["line_items"][0]["product_id"] == str(product.id)

        cleared = put(kept.json()["version"], None)
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["line_items"][0]["product_id"] is None


class TestInvoiceLines:
    def _approved_quote(self, db, client, product):
        customer = _customer(db)
        quote = make_quote(db, product.id, customer=customer)
        _sync_profiles(db, customer.id)
        assert client.post(f"/api/v1/quotes/{quote.id}/approve").status_code == 200
        return quote

    def test_convert_to_invoice_copies_the_product(self, client, db, actor):
        product = _product(db, "Basic plan")
        quote = self._approved_quote(db, client, product)
        resp = client.post(f"/api/v1/quotes/{quote.id}/convert-to-invoice")
        assert resp.status_code == 201, resp.text
        lines = db.query(InvoiceLineItem).all()
        assert [line.product_id for line in lines] == [product.id]

    def test_duplicate_invoice_copies_the_product(self, client, db, actor):
        product = _product(db, "Basic plan")
        quote = self._approved_quote(db, client, product)
        client.post(f"/api/v1/quotes/{quote.id}/convert-to-invoice")
        original = db.query(InvoiceLineItem).one().invoice_id
        resp = client.post(f"/api/v1/invoices/{original}/duplicate")
        assert resp.status_code in (200, 201), resp.text
        assert [line.product_id for line in db.query(InvoiceLineItem).all()] == [
            product.id,
            product.id,
        ]

    def test_an_invoice_line_with_an_unknown_product_is_refused(self, db):
        from app.modules.invoices.schemas import InvoiceCreate

        customer = _customer(db)
        with pytest.raises(BadRequestException):
            InvoiceService(db).create(
                InvoiceCreate(
                    customer_id=customer.id,
                    transaction_date=reporting_date(),
                    due_date=reporting_date() + timedelta(days=14),
                    line_items=[_line(uuid4())],
                )
            )

    def test_a_referenced_product_cannot_be_deleted_by_the_database(self, db):
        product = _product(db, "Basic plan")
        make_quote(db, product.id)
        with pytest.raises(sa.exc.IntegrityError):
            db.execute(sa.delete(Product.__table__).where(Product.id == product.id))
        db.rollback()


class TestSharedLineBuilder:
    """``build_line_items`` is shared with expenses and purchase orders, which
    build rows with ``**item``: its output must construct every consumer."""

    def test_its_dicts_construct_every_line_model(self):
        built = build_line_items([_line(None)])
        assert "product_id" not in built[0]
        for model in (
            QuoteLineItem,
            InvoiceLineItem,
            ExpenseLineItem,
            PurchaseOrderLineItem,
        ):
            model(**built[0])


# The deal desk prices from the products table


class TestDealDesk:
    @pytest.fixture(autouse=True)
    def _catalogue(self, db):
        self.products = {p.name: p for p in seed_design_catalogue(db)}

    def _quote(self, db, owner, deal, *lines, **kwargs):
        return DealQuoteService(db, current_user=owner).create_quote_for_deal(
            deal.id,
            DealQuoteCreateRequest(lines=list(lines), **kwargs),
            user_id=owner.id,
        )

    def test_a_usd_quote_uses_the_list_price_and_stores_the_product(self, db):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        quote = self._quote(
            db,
            owner,
            deal,
            DealQuoteLineInput(product="Microsoft 365 E3", seats=3),
        )
        line = quote.line_items[0]
        assert line.unit_price == Decimal("36.00")
        assert line.product_id == self.products["Microsoft 365 E3"].id

    def test_a_kes_quote_converts_the_usd_list_price(self, db):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db), currency="KES")
        quote = self._quote(
            db,
            owner,
            deal,
            DealQuoteLineInput(product="Microsoft 365 Business Basic", seats=1),
        )
        rate = units_per_usd("KES")
        assert quote.line_items[0].unit_price == (Decimal("6.00") * rate).quantize(
            Decimal("0.01")
        )

    def test_the_catalogue_price_is_the_organisations_own(self, db):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        self.products["Microsoft 365 E3"].usd_per_seat_month = Decimal("40.00")
        db.commit()
        quote = self._quote(
            db, owner, deal, DealQuoteLineInput(product="Microsoft 365 E3", seats=1)
        )
        assert quote.line_items[0].unit_price == Decimal("40.00")

    def test_annual_billing_applies_the_discount_to_the_table_price(self, db):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        quote = self._quote(
            db,
            owner,
            deal,
            DealQuoteLineInput(
                product="Microsoft 365 E5", seats=2, billing_period=BillingPeriod.ANNUAL
            ),
        )
        # 57.00 less 15%, for 12 months.
        assert quote.line_items[0].unit_price == Decimal("48.45") * 12

    def test_the_id_wins_over_the_name_after_a_rename(self, db):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        product = self.products["Microsoft 365 E3"]
        product.name = "Microsoft 365 E3 (2027)"
        db.commit()
        quote = self._quote(
            db,
            owner,
            deal,
            DealQuoteLineInput(
                product="Microsoft 365 E3", product_id=product.id, seats=1
            ),
        )
        line = quote.line_items[0]
        assert line.product_id == product.id
        assert line.item_name == "Microsoft 365 E3 (2027)"

    def test_a_name_match_ignores_case_and_spaces(self, db):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        quote = self._quote(
            db, owner, deal, DealQuoteLineInput(product="  microsoft 365 e3 ", seats=1)
        )
        assert quote.line_items[0].item_name == "Microsoft 365 E3"

    def test_an_inactive_product_is_rejected_listing_the_active_ones(self, db):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        self.products["Microsoft 365 E3"].status = "inactive"
        db.commit()
        with pytest.raises(
            BadRequestException, match="not an active product"
        ) as caught:
            self._quote(
                db, owner, deal, DealQuoteLineInput(product="Microsoft 365 E3", seats=1)
            )
        assert caught.value.extra["field"] == "product"
        assert "Microsoft 365 E5" in caught.value.detail
        assert "Microsoft 365 E3'" not in caught.value.detail.split("Available")[1]

    def test_an_id_naming_an_inactive_product_is_rejected_even_if_the_name_matches(
        self, db
    ):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        product = self.products["Microsoft 365 E3"]
        product.status = "inactive"
        db.commit()
        with pytest.raises(BadRequestException):
            self._quote(
                db,
                owner,
                deal,
                DealQuoteLineInput(
                    product="Microsoft 365 E5", product_id=product.id, seats=1
                ),
            )

    def test_a_new_organisation_cannot_quote_anothers_products(self, db):
        beta = create_organisation(db, "Beta", "beta")
        owner = _owner(db)
        customer = _customer(db)
        deal = _deal(db, owner, customer)
        with tenancy.organisation_scope(beta.id, db):
            assert catalogue.active_products(db) == []
            assert catalogue.first_active_name(db) is None
        assert deal.id  # the first organisation's catalogue is untouched
        assert len(catalogue.active_products(db)) == len(DESIGN_CATALOGUE)

    def test_the_preview_reports_the_resolved_product(self, client, db, actor):
        owner = _owner(db)
        deal = _deal(db, owner, _customer(db))
        product = self.products["Microsoft 365 E3"]
        resp = client.post(
            f"/api/v1/deals/{deal.id}/quotes/preview",
            json={"lines": [{"product": "Microsoft 365 E3", "seats": 2}]},
        )
        assert resp.status_code == 200, resp.text
        line = resp.json()["lines"][0]
        assert line["product"] == "Microsoft 365 E3"
        assert line["product_id"] == str(product.id)


class TestPriceListAndNurture:
    def test_the_price_list_is_the_active_products_in_order(self, client, db, actor):
        _product(db, "Second", "8.00", position=2)
        _product(db, "First", "4.00", position=1)
        _product(db, "Retired", "1.00", position=3, status="inactive")
        payload = client.get("/api/v1/owner/settings/sales-pricing").json()
        assert [(e["name"], e["usd_per_seat_month"]) for e in payload["catalog"]] == [
            ("First", "4.00"),
            ("Second", "8.00"),
        ]
        first = payload["catalog"][0]
        assert first["usd_per_seat_year"] == "48.00"
        assert first["usd_ten_seat_arr"] == "480.00"
        assert first["id"]

    def test_an_empty_catalogue_is_an_empty_price_list(self, client, actor):
        payload = client.get("/api/v1/owner/settings/sales-pricing").json()
        assert payload["catalog"] == []
        assert payload["annual_billing_discount_pct"] == "15"


# Wiring and the module boundary


def test_every_mapper_configures_and_the_app_imports():
    import app.main  # noqa: F401

    configure_mappers()


def test_alembic_sees_every_model():
    from app.common import model_registry
    from app.common.database import Base

    assert "products" in Base.metadata.tables
    assert "owner_profiles" in Base.metadata.tables
    assert "app.modules.products.models" in model_registry.MODEL_MODULES


def test_every_tenant_table_is_tenant_scoped_or_allow_listed():
    from app.common.database import Base

    allowed_elsewhere = {
        "organisation_memberships",
        "organisation_settings",
        "organisation_settings_history",
        "owner_module_settings",
        "audit_events",
        "email_outbox",
        "owner_profiles",
    }
    scoped = set(tenancy.tenant_tables())
    assert "products" in scoped
    for name, table in Base.metadata.tables.items():
        if "owner_profile_id" in table.c and name not in scoped:
            assert name in allowed_elsewhere, f"{name} is not organisation-scoped"


def test_products_never_import_their_consumers():
    forbidden = re.compile(
        r"^\s*(?:from|import)\s+app\.modules\.(quotes|invoices|deals|nurture|owner)\b",
        re.MULTILINE,
    )
    for path in (APP_ROOT / "modules" / "products").glob("*.py"):
        assert not forbidden.search(path.read_text(encoding="utf-8")), path.name


def test_consumers_reach_products_only_through_the_catalogue_port():
    # The ORM models appear in the line item models' foreign keys only (as
    # table names); no consumer imports the model or the service.
    pattern = re.compile(r"app\.modules\.products\.(models|service|schemas|router)\b")
    for module in ("quotes", "invoices", "deals", "nurture", "owner"):
        for path in (APP_ROOT / "modules" / module).glob("*.py"):
            assert not pattern.search(path.read_text(encoding="utf-8")), path


def test_the_seed_constant_is_gone_from_the_application():
    for path in APP_ROOT.rglob("*.py"):
        assert "DEFAULT_PRODUCT_CATALOG" not in path.read_text(encoding="utf-8"), path
