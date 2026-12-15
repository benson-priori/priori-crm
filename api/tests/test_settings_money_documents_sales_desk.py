"""Money and tax, Documents and Sales Desk settings (plan phase 1b).

Pins docs/plans/organisation-settings-preferences-switcher.md:

- the three sections resolve to the seed constants until someone changes
  them, and managers as well as admins may change them;
- exchange rates drive the display conversions and the price list;
- new customers' billing profiles, the quote builder's annual discount and
  new documents' due days follow the saved values (the product catalogue is
  not a setting);
- invalid values are refused field by field, and changes join the history.
"""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.common.fx import units_per_usd, usd_equivalent
from app.common.reporting_time import reporting_date
from app.common.security import create_access_token, hash_password
from app.constants.enums import BillingPeriod, CustomerType, UserRole
from app.constants.settings_defaults import (
    DEFAULT_FX_UNITS_PER_USD,
    DEFAULT_PURCHASE_ORDER_TERMS,
)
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
from app.modules.settings.models import OrganisationSettingsHistory
from tests.conftest import DESIGN_CATALOGUE, seed_design_catalogue

SETTINGS = "/api/v1/settings"
PRICING = "/api/v1/owner/settings/sales-pricing"


@pytest.fixture(autouse=True)
def catalogue(db):
    """The price list and the quote builder read the organisation's products."""
    return seed_design_catalogue(db)


def _seed_user(db, role: UserRole) -> User:
    user = User(
        email=f"{uuid4().hex[:10]}@example.com",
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


def _save(client, user, section: str, value: dict):
    return client.put(
        f"{SETTINGS}/{section}", json={"value": value}, headers=_auth(user)
    )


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


def _profile(db, customer_id, currency) -> CustomerBillingProfile:
    return (
        db.query(CustomerBillingProfile)
        .filter(
            CustomerBillingProfile.customer_id == customer_id,
            CustomerBillingProfile.currency == currency,
        )
        .one()
    )


def _deal(db, owner, customer):
    return DealService(db, current_user=owner).create(
        DealCreate(
            customer_id=customer.id,
            owner_id=owner.id,
            product="Microsoft 365 Business Premium",
            seats=5,
            value=Decimal("1000.00"),
            currency="USD",
        ),
        user_id=owner.id,
    )


_DAYS = ("invoiceDueDays", "quoteValidDays", "expenseDueDays")


class TestSections:
    def test_defaults_are_the_seed_constants(self, client, db):
        admin = _seed_user(db, UserRole.ADMIN)
        resp = client.get(SETTINGS, headers=_auth(admin))
        assert resp.status_code == 200
        sections = {s["key"]: s for s in resp.json()["sections"]}

        money = sections["money"]["value"]
        assert money["kesPerUsd"] == DEFAULT_FX_UNITS_PER_USD["KES"]
        assert "eurPerUsd" not in money and "gbpPerUsd" not in money
        assert money["ratesAsOf"] is None
        assert money["usdBilling"] == {
            "paymentTerms": "30 days",
            "taxTreatment": "Zero-rated (export)",
            "creditLimit": "25000.00",
        }
        assert money["kesBilling"]["taxTreatment"] == "VAT 16%"

        documents = sections["documents"]["value"]
        assert {key: documents[key] for key in _DAYS} == {
            "invoiceDueDays": 30,
            "quoteValidDays": 30,
            "expenseDueDays": 30,
        }
        assert (
            documents["invoicePrefix"],
            documents["quotePrefix"],
            documents["expensePrefix"],
            documents["purchaseOrderPrefix"],
        ) == ("INV", "QT", "EXP", "PO")
        assert documents["invoiceTerms"] is None
        assert documents["purchaseOrderTerms"] == DEFAULT_PURCHASE_ORDER_TERMS
        assert documents["jurisdiction"] == "KE"

        sales_desk = sections["sales_desk"]["value"]
        assert sales_desk["annualBillingDiscountPct"] == "15"
        assert "catalogue" not in sales_desk
        assert "products" not in sections

    def test_managers_edit_only_the_business_sections(self, client, db):
        manager = _seed_user(db, UserRole.MANAGER)
        sections = client.get(SETTINGS, headers=_auth(manager)).json()["sections"]
        editable = {s["key"] for s in sections if s["canEdit"]}
        assert editable == {"money", "documents", "reports", "sales_desk"}

        assert (
            _save(client, manager, "documents", {"invoiceDueDays": 14}).status_code
            == 200
        )
        assert (
            _save(client, manager, "colours", {"primary": "#0b5394"}).status_code == 403
        )

    def test_members_cannot_change_them(self, client, db):
        member = _seed_user(db, UserRole.MEMBER)
        assert _save(client, member, "money", {"kesPerUsd": "140"}).status_code == 403

    def test_invalid_values_name_their_field(self, client, db):
        admin = _seed_user(db, UserRole.ADMIN)
        resp = _save(client, admin, "money", {"kesPerUsd": "0"})
        assert resp.status_code == 422
        assert "value.kesPerUsd" in {
            e["field"] for e in resp.json()["details"]["errors"]
        }

        resp = _save(client, admin, "documents", {"quoteValidDays": 400})
        assert resp.status_code == 422
        assert "value.quoteValidDays" in {
            e["field"] for e in resp.json()["details"]["errors"]
        }

        resp = _save(client, admin, "sales_desk", {"annualBillingDiscountPct": "100"})
        assert resp.status_code == 422
        assert "value.annualBillingDiscountPct" in {
            e["field"] for e in resp.json()["details"]["errors"]
        }

        resp = _save(client, admin, "documents", {"invoicePrefix": "in-"})
        assert resp.status_code == 422

    def test_nested_changes_join_the_history(self, client, db):
        admin = _seed_user(db, UserRole.ADMIN)
        resp = _save(
            client,
            admin,
            "money",
            {
                "kesBilling": {
                    "paymentTerms": "30 days",
                    "taxTreatment": "VAT 16%",
                    "creditLimit": "10000.00",
                }
            },
        )
        assert resp.status_code == 200
        entry = db.query(OrganisationSettingsHistory).one()
        assert entry.section == "money"
        assert entry.before == {
            "kesBilling": {
                "paymentTerms": "14 days",
                "taxTreatment": "VAT 16%",
                "creditLimit": "10000.00",
            }
        }
        assert entry.after["kesBilling"]["paymentTerms"] == "30 days"


class TestMoney:
    def test_rates_drive_conversions_and_the_price_list(self, client, db):
        admin = _seed_user(db, UserRole.ADMIN)
        resp = _save(
            client, admin, "money", {"kesPerUsd": "140.00", "ratesAsOf": "2026-09-01"}
        )
        assert resp.status_code == 200

        pricing = client.get(PRICING, headers=_auth(admin)).json()
        assert pricing["fx_units_per_usd"] == {"USD": "1", "KES": "140.00"}
        assert pricing["rates_as_of"] == "2026-09-01"

        # The request above refreshed the cache the display conversions use.
        assert units_per_usd("KES") == Decimal("140.00")
        assert usd_equivalent(Decimal("1400.00"), "KES") == Decimal("10.00")

    def test_new_customers_start_with_the_billing_defaults(self, client, db):
        admin = _seed_user(db, UserRole.ADMIN)
        resp = _save(
            client,
            admin,
            "money",
            {
                "kesBilling": {
                    "paymentTerms": "On receipt",
                    "taxTreatment": "Exempt",
                    "creditLimit": "5000",
                }
            },
        )
        assert resp.status_code == 200
        assert resp.json()["value"]["kesBilling"]["creditLimit"] == "5000"

        customer = _customer(db)
        kes = _profile(db, customer.id, "KES")
        assert kes.payment_terms == "On receipt"
        assert kes.tax_treatment == "Exempt"
        assert kes.credit_limit == Decimal("5000.00")
        # USD kept its seed values.
        usd = _profile(db, customer.id, "USD")
        assert usd.payment_terms == "30 days"
        assert usd.credit_limit == Decimal("25000.00")


class TestAnnualDiscount:
    def test_price_list_and_quote_builder_follow_the_discount(self, client, db):
        admin = _seed_user(db, UserRole.ADMIN)
        resp = _save(client, admin, "sales_desk", {"annualBillingDiscountPct": "20"})
        assert resp.status_code == 200
        assert resp.json()["value"]["annualBillingDiscountPct"] == "20"

        pricing = client.get(PRICING, headers=_auth(admin)).json()
        assert pricing["annual_billing_discount_pct"] == "20"
        # The catalogue is not a setting: the price list is the products.
        assert [entry["name"] for entry in pricing["catalog"]] == [
            name for name, _ in DESIGN_CATALOGUE
        ]

        product_name, product_price = DESIGN_CATALOGUE[0]
        owner = _seed_user(db, UserRole.MEMBER)
        deal = _deal(db, owner, _customer(db))
        quote = DealQuoteService(db, current_user=owner).create_quote_for_deal(
            deal.id,
            DealQuoteCreateRequest(
                lines=[
                    DealQuoteLineInput(
                        product=product_name,
                        seats=2,
                        billing_period=BillingPeriod.ANNUAL,
                    )
                ]
            ),
            user_id=owner.id,
        )
        # List price less the 20% annual discount, for 12 months.
        monthly = (Decimal(product_price) * Decimal("0.80")).quantize(Decimal("0.01"))
        assert quote.line_items[0].unit_price == monthly * 12


class TestDocuments:
    def test_quote_validity_follows_the_settings(self, client, db):
        manager = _seed_user(db, UserRole.MANAGER)
        assert (
            _save(client, manager, "documents", {"quoteValidDays": 7}).status_code
            == 200
        )

        owner = _seed_user(db, UserRole.MEMBER)
        deal = _deal(db, owner, _customer(db))
        quote = DealQuoteService(db, current_user=owner).create_quote_for_deal(
            deal.id,
            DealQuoteCreateRequest(
                lines=[
                    DealQuoteLineInput(
                        product="Microsoft 365 Business Basic",
                        seats=1,
                        billing_period=BillingPeriod.MONTHLY,
                    )
                ]
            ),
            user_id=owner.id,
        )
        assert quote.due_date == reporting_date() + timedelta(days=7)

    def test_context_carries_the_document_days(self, client, db):
        manager = _seed_user(db, UserRole.MANAGER)
        member = _seed_user(db, UserRole.MEMBER)
        body = client.get("/api/v1/me/context", headers=_auth(member)).json()
        assert {key: body["documents"][key] for key in _DAYS} == {
            "invoiceDueDays": 30,
            "quoteValidDays": 30,
            "expenseDueDays": 30,
        }
        _save(client, manager, "documents", {"expenseDueDays": 45})
        body = client.get("/api/v1/me/context", headers=_auth(member)).json()
        assert body["documents"]["expenseDueDays"] == 45


class TestSalesDeskHistory:
    def test_unchanged_values_record_nothing(self, client, db):
        manager = _seed_user(db, UserRole.MANAGER)
        resp = _save(
            client,
            manager,
            "sales_desk",
            {
                "repTargets": {},
                "stageProbabilities": {
                    "activation": "0.10",
                    "qualification": "0.25",
                    "proposal_quote": "0.50",
                    "negotiation": "0.75",
                },
            },
        )
        assert resp.status_code == 200
        before = db.query(OrganisationSettingsHistory).count()

        # The same probabilities written differently are not a change either.
        resp = _save(
            client,
            manager,
            "sales_desk",
            {
                "repTargets": {},
                "stageProbabilities": {
                    "activation": "0.1",
                    "qualification": "0.25",
                    "proposal_quote": "0.5",
                    "negotiation": "0.75",
                },
            },
        )
        assert resp.status_code == 200
        assert db.query(OrganisationSettingsHistory).count() == before
