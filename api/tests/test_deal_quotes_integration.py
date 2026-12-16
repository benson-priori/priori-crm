"""Business Central quotes that belong to a Sales Desk deal.

They are shown on the deal and in the quote list, survive the deal being
closed, and wait for the customer's billing profile to be synced before they
are issued. Making and syncing Sales Desk quotes is in test_sales_quotes.py.
"""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.common.dependencies import get_current_user
from app.common.fx import usd_equivalent
from app.common.reporting_time import reporting_date
from app.constants.enums import (
    QuoteDisplayStatus,
    QuoteStatus,
    UserRole,
)
from app.constants.settings_defaults import (
    DEFAULT_ANNUAL_BILLING_DISCOUNT_PCT,
    DEFAULT_FX_UNITS_PER_USD,
)
from app.main import app
from app.modules.customers.models import CustomerBillingProfile
from app.modules.deals.schemas import (
    DealCloseRequest,
)
from app.modules.deals.service import DealService
from app.modules.quotes.service import QuoteService
from tests.conftest import DESIGN_CATALOGUE, seed_design_catalogue
from tests.desk import make_customer, make_deal, make_person, make_synced_quote

DEALS_API = "/api/v1/deals"
QUOTES_API = "/api/v1/quotes"
CUSTOMERS_API = "/api/v1/customers"

BASIC = ("Microsoft 365 Business Basic", 10)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _profile(db, customer_id, currency) -> CustomerBillingProfile:
    return (
        db.query(CustomerBillingProfile)
        .filter(
            CustomerBillingProfile.customer_id == customer_id,
            CustomerBillingProfile.currency == currency,
        )
        .one()
    )


def _sync_profiles(db, customer_id) -> None:
    db.query(CustomerBillingProfile).filter(
        CustomerBillingProfile.customer_id == customer_id
    ).update({"synced": True})
    db.flush()


@pytest.fixture
def actor():
    """Install a privileged HTTP actor (approve/convert require it)."""
    identity = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
    app.dependency_overrides[get_current_user] = lambda: identity
    yield identity
    app.dependency_overrides.pop(get_current_user, None)


# --------------------------------------------------------------------------
# Seed defaults (settings_defaults parity with the design exports)
# --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def catalogue(request):
    """Every database test here prices from the design catalogue (the first organisation's)."""
    if request.node.get_closest_marker("no_db"):
        return None
    return seed_design_catalogue(request.getfixturevalue("db"))


def test_annual_discount_and_fx_conventions_seeded():
    assert DEFAULT_ANNUAL_BILLING_DISCOUNT_PCT == "15"
    assert set(DEFAULT_FX_UNITS_PER_USD) == {"USD", "KES"}
    assert DEFAULT_FX_UNITS_PER_USD["USD"] == "1"
    for value in DEFAULT_FX_UNITS_PER_USD.values():
        Decimal(value)  # decimal strings, never floats


# --------------------------------------------------------------------------
# Unsynced-profile issue/finalize gate
# --------------------------------------------------------------------------


def test_unsynced_profile_blocks_issue_and_finalize(db, client, actor):
    # KES throughout so the final conversion step stays inside the
    # invoices module's single-currency-per-customer contract (customer
    # default currency is KES); cross-currency conversion is governed by
    # that pre-existing invoices policy, not by this gate.
    owner = make_person(db)
    customer = make_customer(db)  # profiles start unsynced
    deal = make_deal(db, owner, customer, currency="KES")
    quote = make_synced_quote(db, owner, deal, BASIC)

    # Syncing a Sales Desk quote syncs the profile; editing it undoes that.
    _profile(db, customer.id, "KES").synced = False
    db.commit()

    # Creating a draft against an unsynced profile is allowed; ISSUING is not.
    resp = client.post(f"{QUOTES_API}/{quote.id}/mark-sent")
    assert resp.status_code == 409
    payload = resp.json()
    assert payload["error_code"] == "UnsyncedBillingProfileException"
    assert payload["details"]["profile_code"] == _profile(db, customer.id, "KES").code
    assert payload["details"]["currency"] == "KES"

    # Syncing the profile through the existing endpoint unblocks issuing.
    sync = client.post(f"{CUSTOMERS_API}/{customer.id}/profiles/KES/sync")
    assert sync.status_code == 200
    resp = client.post(f"{QUOTES_API}/{quote.id}/mark-sent")
    assert resp.status_code == 200

    # FINALIZING re-checks: un-sync (an edit resets the flag) and approve
    # must be refused with the same typed error.
    _profile(db, customer.id, "KES").synced = False
    db.flush()
    resp = client.post(f"{QUOTES_API}/{quote.id}/approve")
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "UnsyncedBillingProfileException"

    _sync_profiles(db, customer.id)
    resp = client.post(f"{QUOTES_API}/{quote.id}/approve")
    assert resp.status_code == 200

    # Conversion (push to accounting) is also gated.
    _profile(db, customer.id, "KES").synced = False
    db.flush()
    resp = client.post(f"{QUOTES_API}/{quote.id}/convert-to-invoice")
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "UnsyncedBillingProfileException"

    _sync_profiles(db, customer.id)
    resp = client.post(f"{QUOTES_API}/{quote.id}/convert-to-invoice")
    assert resp.status_code == 201


def test_standalone_quotes_keep_existing_lifecycle(db):
    """Quotes with no deal link predate profiles: never gated."""
    from app.modules.quotes.schemas import QuoteCreate

    customer = make_customer(db)  # profiles exist but stay unsynced
    svc = QuoteService(db)
    quote = svc.create(
        QuoteCreate(
            customer_id=customer.id,
            transaction_date=reporting_date(),
            due_date=reporting_date() + timedelta(days=14),
            line_items=[
                {
                    "item_name": "Consulting",
                    "description": "Advisory retainer",
                    "quantity": Decimal("1"),
                    "unit_price": Decimal("100.00"),
                    "tax_type": "vat_16",
                }
            ],
        )
    )
    assert quote.deal_id is None
    # No UnsyncedBillingProfileException despite the unsynced profiles.
    assert svc.mark_as_sent(quote.id).status == QuoteStatus.SENT


# --------------------------------------------------------------------------
# Both-sides visibility + list contract (USD-equivalent totals)
# --------------------------------------------------------------------------


def test_quote_visible_from_both_sides_with_list_contract(db, client, actor):
    owner = make_person(db)
    customer = make_customer(db)
    deal = make_deal(db, owner, customer, currency="KES")

    created = make_synced_quote(db, owner, deal, BASIC)
    db.commit()

    kes_profile = _profile(db, customer.id, "KES")
    expected_usd = usd_equivalent(created.total_due, "KES")

    # Side 1: the deal detail embeds the linked quote.
    detail = client.get(f"{DEALS_API}/{deal.id}")
    assert detail.status_code == 200
    (embed,) = detail.json()["quotes"]
    assert embed["id"] == str(created.id)
    assert embed["company_name"] == "Baraka Logistics"
    assert embed["billing_profile_code"] == kes_profile.code
    assert embed["currency"] == "KES"
    assert Decimal(str(embed["total_due"])) == created.total_due
    assert Decimal(str(embed["total_usd_equivalent"])) == expected_usd
    assert embed["display_status"] == "Draft"

    # Side 2: the quote list carries the Sales Desk columns.
    listed = client.get(QUOTES_API)
    assert listed.status_code == 200
    (row,) = listed.json()["items"]
    assert row["deal_id"] == str(deal.id)
    assert row["billing_profile_code"] == kes_profile.code
    assert Decimal(str(row["total_usd_equivalent"])) == expected_usd
    assert row["display_status"] == "Draft"


def test_usd_quote_equivalent_equals_total(db, client, actor):
    owner = make_person(db)
    customer = make_customer(db)
    deal = make_deal(db, owner, customer)  # USD

    make_synced_quote(db, owner, deal, BASIC)
    db.commit()

    (row,) = client.get(QUOTES_API).json()["items"]
    assert Decimal(str(row["total_usd_equivalent"])) == Decimal(str(row["total_due"]))


# --------------------------------------------------------------------------
# Builder preview (design-calibrated; nothing persisted)
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# No duplicated pricing logic
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# Deal closure semantics
# --------------------------------------------------------------------------


def test_quotes_survive_deal_closure_unchanged(db, client, actor):
    owner = make_person(db)
    customer = make_customer(db)
    deal = make_deal(db, owner, customer)
    quote = make_synced_quote(db, owner, deal, BASIC)
    before = (quote.status, quote.total_due, quote.subtotal, quote.version)

    DealService(db, current_user=owner).close(
        deal.id, DealCloseRequest(result="won", note="Signed.")
    )

    db.refresh(quote)
    assert quote.deal_id == deal.id  # closure never touches quotes
    assert (quote.status, quote.total_due, quote.subtotal, quote.version) == before

    # Still embedded on the closed deal's detail.
    detail = client.get(f"{DEALS_API}/{deal.id}")
    assert detail.status_code == 200
    assert [q["id"] for q in detail.json()["quotes"]] == [str(quote.id)]


# --------------------------------------------------------------------------
# Display-status mapping (documented contract)
# --------------------------------------------------------------------------


@pytest.mark.no_db
def test_display_status_mapping_is_exhaustive_and_matches_docs():
    expected = {
        QuoteStatus.DRAFT: QuoteDisplayStatus.DRAFT,
        QuoteStatus.EXPIRED: QuoteDisplayStatus.DRAFT,
        QuoteStatus.SENT: QuoteDisplayStatus.PENDING,
        QuoteStatus.APPROVED: QuoteDisplayStatus.PENDING,
        QuoteStatus.INVOICED: QuoteDisplayStatus.SYNCED,
    }
    assert set(expected) == set(QuoteStatus)  # exhaustive over the lifecycle
    for status, display in expected.items():
        assert QuoteDisplayStatus.from_quote_status(status) is display
        assert QuoteDisplayStatus.from_quote_status(status.value) is display
    assert [d.value for d in QuoteDisplayStatus] == ["Draft", "Pending", "Synced"]


# --------------------------------------------------------------------------
# Price-list read (GET /owner/settings/sales-pricing)
# --------------------------------------------------------------------------


def test_sales_pricing_settings_read(db, client, actor):
    resp = client.get("/api/v1/owner/settings/sales-pricing")
    assert resp.status_code == 200
    payload = resp.json()

    assert payload["annual_billing_discount_pct"] == "15"
    assert payload["fx_units_per_usd"] == DEFAULT_FX_UNITS_PER_USD

    catalog = payload["catalog"]
    assert [e["name"] for e in catalog] == [name for name, _ in DESIGN_CATALOGUE]
    assert all(e["id"] for e in catalog)
    # Derived columns match Quotes___Pricing.svg: Annual/seat = monthly x 12,
    # 10-seat ARR = monthly x 12 x 10 (raw list-price maths, no discounts).
    basic = catalog[0]
    assert basic["usd_price"] == "6.00"
    assert basic["usd_per_seat_year"] == "72.00"
    assert basic["usd_ten_seat_arr"] == "720.00"
    e5 = next(e for e in catalog if e["name"] == "Microsoft 365 E5")
    assert e5["usd_per_seat_year"] == "684.00"
    assert e5["usd_ten_seat_arr"] == "6840.00"
