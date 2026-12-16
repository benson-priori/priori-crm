"""What a product costs in each currency: its kind, category and fixed prices."""

from decimal import Decimal as D

import pytest

from app.common import tenancy
from app.constants.enums import BillingPeriod, ProductKind, UserRole
from app.modules.deals.quotes_integration import DealQuoteService
from app.modules.deals.schemas import DealQuoteLineInput
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.products.models import Product, ProductPrice
from app.modules.settings import cache
from tests.conftest import auth_headers, create_organisation
from tests.sales_helpers import make_customer
from tests.test_reports import user

API = "/api/v1/products"
CURRENCIES = "/api/v1/settings/currencies"
EUR = {"code": "EUR", "kesRate": "140"}


@pytest.fixture
def headers(db):
    return auth_headers(user(db, UserRole.ADMIN))


@pytest.fixture
def create(client, headers):
    def _create(status=201, **values):
        payload = {"name": "Premium", "usdPrice": "22.00", **values}
        response = client.post(API, json=payload, headers=headers)
        assert response.status_code == status, response.text
        return response.json()

    return _create


@pytest.fixture
def change(client, headers):
    def _change(product, status=200, **values):
        response = client.put(
            f"{API}/{product['id']}?expectedVersion={product['version']}",
            json=values,
            headers=headers,
        )
        assert response.status_code == status, response.text
        return response.json()

    return _change


@pytest.fixture
def currencies(client, headers):
    def _currencies(*entries, status=200):
        response = client.put(
            CURRENCIES,
            json={
                "value": {"currencies": [{"code": "KES"}, {"code": "USD"}, *entries]}
            },
            headers=headers,
        )
        assert response.status_code == status, response.text
        return response.json()

    return _currencies


def prices(product) -> dict:
    return {p["currency"]: (p["price"], p["fixed"]) for p in product["price_list"]}


def test_a_price_is_converted_until_one_is_fixed(create, change):
    product = create()
    assert prices(product) == {"KES": ("2849.00", False), "USD": ("22.00", False)}

    product = change(product, prices=[{"currency": "KES", "price": "2860"}])
    assert prices(product) == {"KES": ("2860.00", True), "USD": ("22.00", False)}
    assert product["version"] == 2

    # A new dollar price moves the converted ones only.
    product = change(product, usdPrice="23.00")
    assert prices(product)["KES"] == ("2860.00", True)

    product = change(product, prices=[])
    assert prices(product)["KES"] == ("2978.50", False)


def test_the_same_prices_again_change_nothing(create, change):
    product = create(prices=[{"currency": "KES", "price": "2860.00"}])
    again = change(product, prices=[{"currency": "KES", "price": "2860"}])
    assert again["version"] == product["version"]


def test_a_service_has_no_yearly_figures(create):
    product = create(
        name="Email migration",
        kind="service",
        category=" Services ",
        usdPrice="20.00",
        prices=[{"currency": "KES", "price": "2500.00"}],
    )
    assert product["kind"] == "service"
    assert product["category"] == "Services"
    assert product["usd_per_seat_year"] is None
    assert product["usd_ten_seat_arr"] is None
    assert create(name="Plain")["category"] == "Other"


@pytest.mark.parametrize(
    "values",
    [
        {"kind": "bundle"},
        {"category": "c" * 61},
        {"prices": [{"currency": "USD", "price": "1.00"}]},
        {"prices": [{"currency": "KES", "price": "0"}]},
        {"prices": [{"currency": "KES", "price": "1.005"}]},
        {"prices": [{"currency": "XYZ", "price": "1.00"}]},
        {
            "prices": [
                {"currency": "KES", "price": "1.00"},
                {"currency": "KES", "price": "2.00"},
            ]
        },
    ],
)
def test_bad_values_are_refused(create, values):
    create(422, **values)


def test_required_values_cannot_be_emptied(create, change):
    product = create()
    for field in ("usdPrice", "kind", "prices"):
        change(product, 422, **{field: None})


def test_a_price_needs_a_currency_that_is_on(create, change, currencies):
    euros = [{"currency": "EUR", "price": "20.00"}]
    create(400, prices=euros)

    currencies(EUR)
    product = create(prices=euros)
    assert prices(product)["EUR"] == ("20.00", True)

    # Off: the price is kept for when it is back on, but not shown or replaced.
    currencies({**EUR, "enabled": False})
    product = change(product, name="Renamed", prices=euros)
    assert "EUR" not in prices(product)
    # A currency a price is in cannot be taken off the list.
    currencies(status=422)


def test_changes_are_audited_with_their_prices(db, create, change):
    from app.common.audit import AuditEvent

    product = change(create(), prices=[{"currency": "KES", "price": "2860.00"}])
    event = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "updated", AuditEvent.entity_type == "product")
        .one()
    )
    assert str(event.entity_id) == product["id"]
    assert event.before["prices"] == {}
    assert event.after["prices"] == {"KES": "2860.00"}


def test_prices_stay_in_their_organisation(client, db, create):
    create(prices=[{"currency": "KES", "price": "2860.00"}])
    other = create_organisation(db, "Other", "other")
    with tenancy.organisation_scope(other.id, db):
        assert db.query(ProductPrice).all() == []
    with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
        assert db.query(ProductPrice).count() == 1


def test_deleting_a_product_deletes_its_prices(client, db, headers, create):
    product = create(prices=[{"currency": "KES", "price": "2860.00"}])
    assert client.delete(f"{API}/{product['id']}", headers=headers).status_code == 204
    with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
        assert db.query(ProductPrice).count() == 0


def test_the_price_list_carries_every_currency(client, headers, create):
    create(prices=[{"currency": "KES", "price": "2860.00"}])
    body = client.get("/api/v1/owner/settings/sales-pricing", headers=headers).json()
    (entry,) = body["catalog"]
    assert entry["usd_price"] == "22.00"
    assert entry["prices"] == {"KES": "2860.00", "USD": "22.00"}


def test_a_deal_quote_line_uses_the_fixed_price_and_charges_a_service_once(db):
    with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
        for position, (name, kind, usd, kes) in enumerate(
            (
                ("Premium", ProductKind.SEAT, "22.00", "2860.00"),
                ("Migration", ProductKind.SERVICE, "20.00", "2500.00"),
            ),
            start=1,
        ):
            db.add(
                Product(
                    name=name,
                    kind=kind,
                    usd_price=D(usd),
                    position=position,
                    prices=[ProductPrice(currency="KES", price=D(kes))],
                )
            )
        db.flush()
        customer = make_customer(db)
        profile = next(p for p in customer.billing_profiles if p.currency == "KES")
        cache.load(db)
        seat, service = DealQuoteService(db)._derive_line_items(
            [
                DealQuoteLineInput(
                    product=name, seats=60, billing_period=BillingPeriod.ANNUAL
                )
                for name in ("Premium", "Migration")
            ],
            profile,
        )
    assert seat["unit_price"] == D("2431.00") * 12
    assert (service["unit_price"], service["months"]) == (D("2500.00"), 1)
