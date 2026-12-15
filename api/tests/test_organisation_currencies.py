"""Currencies an organisation sets up itself (Settings > Currencies).

An admin lists them with their shilling rates. Turning one off stops anything
new in it and leaves what exists alone.
"""

from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from app.common import tenancy
from app.common.exceptions import BadRequestException
from app.common.fx import convert_from_usd, tax_currency_rate, usd_equivalent
from app.constants.enums import BillingPeriod, TaxType, UserRole
from app.modules.customers.schemas import CustomerUpdate
from app.modules.customers.service import CustomerService
from app.modules.deals.quotes_integration import DealQuoteService
from app.modules.deals.schemas import (
    DealCreate,
    DealQuoteCreateRequest,
    DealQuoteLineInput,
    DealUpdate,
)
from app.modules.deals.service import DealService
from app.modules.expenses.schemas import ExpenseUpdate
from app.modules.invoices.schemas import InvoiceUpdate
from app.modules.invoices.service import InvoiceService
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.quotes.service import QuoteService
from app.modules.settings import cache
from app.modules.settings.models import OrganisationSettingsHistory
from app.modules.settings.sections import CurrencySettings
from app.modules.vendors.schemas import VendorUpdate
from app.modules.vendors.service import VendorService
from tests.conftest import auth_headers, create_organisation, seed_design_catalogue
from tests.purchase_helpers import (
    bill,
    expenses,
    make_expense,
    make_order,
    make_vendor,
    orders,
    pay_vendor,
)
from tests.sales_helpers import line, make_customer, make_invoice, make_quote, pay
from tests.test_reports import REPORTS, query, user

URL = "/api/v1/settings/currencies"
MONEY = "/api/v1/settings/money"
KES, USD = {"code": "KES"}, {"code": "USD"}
EUR = {"code": "EUR", "kesRate": "140"}
EUR_OFF = {**EUR, "enabled": False}


@pytest.fixture
def admin(db):
    return user(db, UserRole.ADMIN)


@pytest.fixture
def save(client, db, admin):
    """Save the whole currency list as an admin, expecting ``status``."""

    def _save(*entries, status=200, url=URL, value=None):
        response = client.put(
            url,
            json={"value": value or {"currencies": list(entries)}},
            headers=auth_headers(admin),
        )
        assert response.status_code == status, response.text
        cache.load(db)
        return response.json()

    # Services called directly read the settings the request saved.
    with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
        yield _save


def profiles(db, customer) -> dict:
    db.refresh(customer)
    return {profile.currency: profile for profile in customer.billing_profiles}


def make_deal(db, owner, customer, currency):
    return DealService(db, current_user=owner).create(
        DealCreate(
            customer_id=customer.id,
            owner_id=owner.id,
            product="Microsoft 365 Business Basic",
            seats=1,
            value=D("1000.00"),
            currency=currency,
        ),
        user_id=owner.id,
    )


# The setting


def test_every_organisation_starts_with_shillings_and_dollars(client, admin):
    found = client.get("/api/v1/settings", headers=auth_headers(admin)).json()
    section = next(s for s in found["sections"] if s["key"] == "currencies")
    assert [(c["code"], c["enabled"]) for c in section["value"]["currencies"]] == [
        ("KES", True),
        ("USD", True),
    ]
    assert section["canEdit"] is True


def test_an_admin_adds_currencies_and_it_is_recorded(client, db, admin, save):
    save(
        KES,
        USD,
        EUR,
        {"code": "UGX", "kesRate": "0.035"},
        {"code": "GBP", "kesRate": 165},
    )
    context = client.get("/api/v1/me/context", headers=auth_headers(admin)).json()
    assert [c["code"] for c in context["currencies"]["currencies"]] == [
        "KES",
        "USD",
        "EUR",
        "UGX",
        "GBP",
    ]
    entry = db.query(OrganisationSettingsHistory).one()
    assert (entry.section, entry.actor_id) == ("currencies", admin.id)


@pytest.mark.parametrize("role", [UserRole.MANAGER, UserRole.MEMBER])
def test_only_an_admin_may_change_them(client, db, role):
    person = user(db, role)
    response = client.put(
        URL,
        json={"value": {"currencies": [KES, USD, EUR]}},
        headers=auth_headers(person),
    )
    assert response.status_code == 403


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("entries", "says"),
    [
        ([KES, USD, {"code": "XXX", "kesRate": "1"}], "ISO 4217"),
        ([KES, USD, {"code": "eur", "kesRate": "1"}], "pattern"),
        # Three decimals: its smallest unit could not be recorded.
        ([KES, USD, {"code": "KWD", "kesRate": "420"}], "ISO 4217"),
        ([KES, USD, {"code": "EUR"}], "one EUR is worth"),
        ([KES, USD, {"code": "EUR", "kesRate": "0"}], "greater than 0"),
        ([KES, USD, EUR, EUR], "only once"),
        ([KES, {"code": "USD", "kesRate": "130"}], "Money and tax"),
        ([KES, EUR], "Turn it off instead"),
        ([USD, EUR], "always on"),
        ([{**KES, "enabled": False}, USD], "always on"),
    ],
)
def test_a_list_that_cannot_work_is_refused(entries, says):
    with pytest.raises(ValidationError, match=says):
        CurrencySettings.model_validate({"currencies": entries})


def test_reports_must_open_in_a_currency_that_is_on(save):
    save(url=MONEY, value={"reportingCurrency": "EUR"}, status=422)
    save(KES, USD, EUR)
    save(url=MONEY, value={"reportingCurrency": "EUR"})
    body = save(KES, USD, EUR_OFF, status=422)
    assert "Reports open in EUR" in body["error"]


def test_a_used_currency_can_be_turned_off_but_not_removed(db, save):
    save(KES, USD, EUR, {"code": "GBP", "kesRate": "165"})
    make_vendor(db, currency="EUR")
    db.commit()
    # Nothing uses GBP, so it can go.
    save(KES, USD, EUR)
    assert "EUR cannot be removed" in save(KES, USD, status=422)["error"]
    save(KES, USD, EUR_OFF)


# Rates


def test_rates_go_through_the_shilling(db, save):
    save(KES, USD, EUR)
    save(url=MONEY, value={"kesPerUsd": "130"})
    assert tax_currency_rate("EUR") == D("140")
    assert usd_equivalent(D("130.00"), "EUR") == D("140.00")
    assert convert_from_usd(D("14.00"), "EUR") == D("13.00")
    with pytest.raises(ValueError, match="GBP"):
        usd_equivalent(D("1"), "GBP")


def test_the_price_list_gives_every_rate(client, admin, save):
    save(KES, USD, {"code": "EUR", "kesRate": "129.50"})
    pricing = client.get(
        "/api/v1/owner/settings/sales-pricing", headers=auth_headers(admin)
    ).json()
    assert {code: D(rate) for code, rate in pricing["fx_units_per_usd"].items()} == {
        "KES": D("129.50"),
        "USD": 1,
        "EUR": 1,
    }


# Customers and their billing profiles


def test_a_currency_never_turned_on_is_refused_everywhere(db, admin):
    customer, vendor = make_customer(db), make_vendor(db)
    for attempt in (
        lambda: make_customer(db, currency="EUR"),
        lambda: make_customer(db, primary_currency="EUR"),
        lambda: make_vendor(db, currency="EUR"),
        lambda: make_deal(db, admin, customer, "EUR"),
        lambda: CustomerService(db).update(
            customer.id, CustomerUpdate(currency="EUR"), customer.version
        ),
        lambda: VendorService(db).update(
            vendor.id, VendorUpdate(currency="EUR"), vendor.version
        ),
    ):
        with pytest.raises(BadRequestException, match="EUR is not turned on"):
            attempt()


def test_profiles_are_made_when_a_currency_is_first_used(db, admin, save):
    existing = make_customer(db, "Existing")
    db.commit()
    save(KES, USD, EUR)
    # Adding a currency touches nobody.
    assert set(profiles(db, existing)) == {"KES", "USD"}
    assert set(profiles(db, make_customer(db))) == {"KES", "USD"}

    make_deal(db, admin, existing, "EUR")
    make_deal(db, admin, existing, "EUR")
    found = profiles(db, existing)
    assert set(found) == {"KES", "USD", "EUR"}
    # The same number as the customer's other profiles.
    assert found["EUR"].code == found["USD"].code.replace("-USD", "-EUR")

    european = make_customer(db, currency="EUR", credit_limit=D("500"))
    assert profiles(db, european)["EUR"].credit_limit == D("500.00")

    moved = make_customer(db)
    CustomerService(db).update(moved.id, CustomerUpdate(currency="EUR"), moved.version)
    assert "EUR" in profiles(db, moved)


def test_a_new_profile_starts_with_the_currencys_own_defaults(db, save):
    save(url=MONEY, value={"kesPerUsd": "140"})
    save(
        KES,
        USD,
        {"code": "EUR", "kesRate": "280"},
        {
            "code": "GBP",
            "kesRate": "165",
            "billing": {
                "paymentTerms": "7 days",
                "taxTreatment": "Exempt",
                "creditLimit": "900",
            },
        },
    )
    euro = profiles(db, make_customer(db, currency="EUR"))["EUR"]
    # The USD profile's terms, with its 25,000 limit converted.
    assert (euro.payment_terms, euro.credit_limit) == ("30 days", D("12500.00"))
    pound = profiles(db, make_customer(db, currency="GBP"))["GBP"]
    assert (pound.payment_terms, pound.tax_treatment) == ("7 days", "Exempt")


def test_with_dollars_off_new_customers_get_no_dollar_profile(db, save):
    save(KES, {**USD, "enabled": False})
    assert set(profiles(db, make_customer(db))) == {"KES"}


# Documents


def test_turning_a_currency_off_stops_new_and_keeps_old(db, admin, save):
    seed_design_catalogue(db)
    save(KES, USD, EUR)
    customer = make_customer(db, currency="EUR")
    vendor = make_vendor(db, currency="EUR")
    deal = make_deal(db, admin, customer, "EUR")
    draft = make_invoice(db, customer)
    quote = make_quote(db, customer)
    QuoteService(db).mark_as_sent(quote.id)
    expense = make_expense(db, vendor)
    order = make_order(db, vendor, "received")
    db.commit()
    save(KES, USD, EUR_OFF)

    quote_request = DealQuoteCreateRequest(
        lines=[
            DealQuoteLineInput(
                product="Microsoft 365 Business Basic",
                seats=1,
                billing_period=BillingPeriod.MONTHLY,
            )
        ]
    )
    for attempt in (
        lambda: make_customer(db, currency="EUR"),
        lambda: make_vendor(db, currency="EUR"),
        lambda: make_deal(db, admin, customer, "EUR"),
        lambda: make_invoice(db, customer),
        lambda: make_quote(db, customer),
        lambda: make_expense(db, vendor),
        lambda: make_order(db, vendor),
        lambda: InvoiceService(db).duplicate_invoice(draft.id),
        lambda: QuoteService(db).duplicate_quote(quote.id),
        lambda: QuoteService(db).convert_to_invoice(quote.id),
        lambda: expenses(db).duplicate(expense.id),
        lambda: orders(db).duplicate(order.id),
        lambda: bill(db, order),
        lambda: DealQuoteService(db, current_user=admin).create_quote_for_deal(
            deal.id, quote_request
        ),
    ):
        with pytest.raises(BadRequestException, match="EUR is not turned on"):
            attempt()

    # What exists is edited, issued, paid and moved along as before.
    service = InvoiceService(db)
    service.update(draft.id, InvoiceUpdate(notes="Thanks"), draft.version)
    service.mark_as_sent(draft.id)
    pay(db, draft, "100.00")
    assert draft.balance_due == 0
    expenses(db).update(expense.id, ExpenseUpdate(notes="Paid"), expense.version)
    pay_vendor(db, expense, "100.00")
    assert expense.balance_due == 0
    CustomerService(db).update(
        customer.id, CustomerUpdate(city="Berlin", currency="EUR"), customer.version
    )
    DealService(db, current_user=admin).update(
        deal.id, DealUpdate(seats=3, currency="EUR"), deal.version
    )


def test_a_draft_cannot_move_into_a_currency_that_is_off(db, save):
    save(KES, USD, EUR)
    european, local = make_customer(db, currency="EUR"), make_customer(db)
    draft = make_invoice(db, local)
    db.commit()
    save(KES, USD, EUR_OFF)
    with pytest.raises(BadRequestException, match="EUR is not turned on"):
        InvoiceService(db).update(
            draft.id, InvoiceUpdate(customer_id=european.id), draft.version
        )


def test_list_prices_are_converted_into_the_new_currency(db, admin, save):
    seed_design_catalogue(db)
    save(url=MONEY, value={"kesPerUsd": "140"})
    save(KES, USD, {"code": "EUR", "kesRate": "175"})
    deal = make_deal(db, admin, make_customer(db, currency="EUR"), "EUR")
    quote = DealQuoteService(db, current_user=admin).create_quote_for_deal(
        deal.id,
        DealQuoteCreateRequest(
            lines=[
                DealQuoteLineInput(
                    product="Microsoft 365 Business Basic",
                    seats=10,
                    billing_period=BillingPeriod.MONTHLY,
                )
            ]
        ),
    )
    # USD 6.00 a seat is EUR 4.80 at 140 and 175 shillings.
    assert (quote.currency, quote.subtotal) == ("EUR", D("48.00"))


# Reports


def test_reports_keep_each_currency_apart_and_vat_converts(client, db, admin, save):
    save(KES, USD, EUR)
    vat = {"tax_type": TaxType.VAT_16}
    for currency, price in (("KES", "1000"), ("USD", "50"), ("EUR", "10")):
        make_invoice(
            db,
            make_customer(db, currency=currency),
            sent=True,
            dated=-1,
            lines=[line(price) | vat],
        )
    make_expense(db, make_vendor(db, currency="EUR"), dated=-1, lines=[line("5") | vat])
    db.commit()
    save(url="/api/v1/settings/reports", value={"startingCash": {"EUR": "70.00"}})
    # A currency that is off is still reported.
    save(KES, USD, EUR_OFF)

    def get(name, currency, status=200):
        response = client.get(
            REPORTS[name], params=query(currency=currency), headers=auth_headers(admin)
        )
        assert response.status_code == status, response.text
        return response.json()

    for currency, revenue in (("KES", 1000), ("USD", 50), ("EUR", 10)):
        income = get("income", currency)
        assert income["currency"] == currency
        assert D(income["revenue"]["total"]["amount"]) == revenue
    assert D(get("income", "EUR")["net_profit"]["amount"]) == 5
    assert D(get("cashflow", "EUR")["closing_cash"]["amount"]) == 70
    assert D(get("sales", "EUR")["metrics"]["net_revenue"]) == 10
    assert D(get("purchases", "EUR")["vendors"][0]["actual_spend"]) == 5

    # In shillings, at the rates in Settings: 1,000 + 50 x 129.50 + 10 x 140.
    converted = get("vat", "KES")
    assert converted["conversion"]["currencies"] == ["EUR", "USD"]
    assert converted["conversion"]["estimated_document_count"] == 3
    assert (
        sum(D(row["taxable_value"]) for row in converted["sales_by_tax_type"]) == 8875
    )
    assert D(get("vat", "EUR")["sales_by_tax_type"][0]["taxable_value"]) == 10

    assert "not one of your organisation" in get("sales", "GBP", 422)["error"]
    for path in ("dashboard", "pipeline/overview"):
        url = f"/api/v1/sales-desk/{path}"
        for currency, status in (("EUR", 200), ("GBP", 422)):
            response = client.get(
                url, params={"currency": currency}, headers=auth_headers(admin)
            )
            assert response.status_code == status, response.text


# Other organisations


def test_another_organisation_has_its_own_currencies(client, db, admin, save):
    other = create_organisation(db, "Other Ltd", "other")
    db.add(
        OrganisationMembership(
            owner_profile_id=other.id,
            user_id=admin.id,
            role=UserRole.ADMIN.value,
            status="active",
        )
    )
    db.commit()
    save(KES, USD, EUR)
    make_vendor(db, currency="EUR")
    db.commit()
    theirs = auth_headers(admin, other.id)

    vendor = {"vendorName": "Theirs", "currency": "EUR"}
    refused = client.post("/api/v1/vendors", json=vendor, headers=theirs)
    assert refused.status_code == 400, refused.text
    assert (
        client.get(
            REPORTS["sales"], params=query(currency="EUR"), headers=theirs
        ).status_code
        == 422
    )

    # They add and remove it freely: only their own records count as use.
    for entries in ([KES, USD, {**EUR, "kesRate": "150"}], [KES, USD]):
        response = client.put(
            URL, json={"value": {"currencies": entries}}, headers=theirs
        )
        assert response.status_code == 200, response.text
    with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
        assert cache.load(db).kes_rate("EUR") == D("140")
