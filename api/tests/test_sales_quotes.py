"""Sales Desk quotes: pricing, saving, status, sync and separation."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy.exc import IntegrityError

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.exceptions import BadRequestException
from app.common.reporting_time import reporting_date
from app.constants.enums import DealStage, ProductKind, SalesQuoteBilling
from app.modules.customers.models import Customer
from app.modules.deals.models import Deal
from app.modules.deals.schemas import DealCloseRequest
from app.modules.deals.service import DealService
from app.modules.invoices.models import Invoice
from app.modules.owner.models import OwnerModuleSetting
from app.modules.products.models import Product, ProductPrice
from app.modules.quotes.models import Quote
from app.modules.quotes.service import QuoteService
from app.modules.sales_quotes.models import SalesQuote, SalesQuoteLine
from app.modules.sales_quotes.pricing import price_line
from app.modules.sales_quotes.service import SalesQuoteService
from tests.conftest import (
    FIRST_ORGANISATION_ID,
    USING_POSTGRES,
    auth_headers,
    create_organisation,
)
from tests.desk import (
    join,
    make_company,
    make_customer,
    make_deal,
    make_person,
    make_sales_quote,
    make_synced_quote,
    save_settings,
)

pytestmark = pytest.mark.skipif(not USING_POSTGRES, reason="needs PostgreSQL")

API = "/api/v1/sales-desk/quotes"
TODAY = reporting_date()

#: The prototype's products: name, kind, US dollars, shillings.
PRODUCTS = (
    ("Business Standard", "seat", "12.50", "1820"),
    ("Business Premium", "seat", "22.00", "2860"),
    ("Microsoft 365 E3", "seat", "36.00", "4680"),
    ("Teams Phone", "seat", "8.00", "1040"),
    ("Email migration", "service", "20.00", "2500"),
    ("Onboarding", "service", "300.00", "35000"),
)
PREMIUM = ("Business Premium", 60)


@pytest.fixture(autouse=True)
def products(db):
    made = {}
    for position, (name, kind, usd, kes) in enumerate(PRODUCTS, start=1):
        made[name] = Product(
            name=name,
            kind=kind,
            usd_price=D(usd),
            position=position,
            prices=[ProductPrice(currency="KES", price=D(kes))],
        )
    db.add_all(made.values())
    db.commit()
    return made


@pytest.fixture
def rep(db):
    return make_person(db)


@pytest.fixture
def deal(db, rep):
    return make_deal(db, rep, make_company(db, currency="KES"), currency="KES")


@pytest.fixture
def call(client, db):
    """Call the API as a person and check the status."""

    def _call(person, method, path="", status=200, organisation=None, **kwargs):
        db.commit()
        headers = (
            auth_headers(person, organisation) if organisation else auth_headers(person)
        )
        response = client.request(method, f"{API}{path}", headers=headers, **kwargs)
        assert response.status_code == status, response.text
        db.expire_all()
        return response.json() if response.content else None

    return _call


def line(product, quantity=1, **values):
    return {"productId": str(product.id), "quantity": quantity, **values}


def body(deal, *lines, **values):
    return {"dealId": str(deal.id), "lines": list(lines), **values}


def accepted(db, rep, deal, *lines, **values):
    quote = make_sales_quote(db, rep, deal, *lines, **values)
    service = SalesQuoteService(db, current_user=rep)
    service.mark_sent(quote.id)
    service.accept(quote.id)
    return quote


def notes(deal, kind="quote"):
    return [activity.note for activity in deal.activities if activity.type == kind]


# Pricing


@pytest.mark.parametrize(
    ("currency", "lines", "listed", "annual", "one_off"),
    [
        ("KES", [PREMIUM], "2059200", "1750320", "0"),
        (
            "KES",
            [("Business Standard", 85), ("Email migration", 85, {"discount_pct": 10})],
            "2068900",
            "1577940",
            "191250",
        ),
        ("USD", [("Microsoft 365 E3", 25, {"discount_pct": 5})], "10800", "8721", "0"),
        ("KES", [("Business Premium", 30)], "1029600", "875160", "0"),
        (
            "KES",
            [("Business Standard", 15), ("Onboarding", 1)],
            "362600",
            "278460",
            "35000",
        ),
        (
            "KES",
            [("Teams Phone", 24, {"billing": "monthly"})],
            "299520",
            "299520",
            "0",
        ),
    ],
)
def test_the_prototypes_quotes_cost_the_same(
    db, rep, call, products, currency, lines, listed, annual, one_off
):
    deal = make_deal(
        db, rep, make_company(db, currency=currency), currency=currency, value=0
    )
    quote = make_sales_quote(db, rep, deal, *lines)
    shown = call(rep, "GET", f"/{quote.id}")
    assert (D(shown["list_total"]), D(shown["annual_total"])) == (D(listed), D(annual))
    assert D(shown["one_off_total"]) == D(one_off)
    assert D(shown["total"]) == D(annual) + D(one_off)
    assert D(shown["discount_total"]) == D(listed) - D(shown["total"])
    # The preview is the same sum, and saves nothing.
    preview = call(
        rep,
        "POST",
        "/preview",
        json={
            "currency": currency,
            "lines": [
                {
                    "productId": str(products[name].id),
                    "quantity": quantity,
                    "billing": dict(*extra).get("billing", "annual"),
                    "discountPct": dict(*extra).get("discount_pct", 0),
                }
                for name, quantity, *extra in lines
            ],
        },
    )
    assert {key: preview[key] for key in ("total", "list_total", "lines")} == {
        key: shown[key] for key in ("total", "list_total", "lines")
    }
    assert db.query(SalesQuote).count() == 1
    # A quote with an annual cost makes the deal worth that.
    assert db.get(Deal, deal.id).value == D(annual)


def test_the_unit_price_is_rounded_before_it_is_multiplied():
    price = price_line(
        kind=ProductKind.SEAT,
        list_price=D("8.25"),
        billing=SalesQuoteBilling.ANNUAL,
        quantity=7,
        discount_pct=D("2.5"),
        annual_discount_pct=D("15"),
    )
    # 6.8371875 a month is 6.84.
    assert (price.unit_price, price.line_total) == (D("6.84"), D("574.56"))


# Saving


def test_a_new_quote_moves_the_deal_and_is_logged(db, rep, deal, products, call):
    made = call(
        rep,
        "POST",
        status=201,
        json=body(deal, line(products["Business Premium"], 60), notes="  "),
    )
    day = TODAY.strftime("%Y%m%d")
    assert made["quote_number"].startswith(f"QTE-{day}-")
    assert (made["status"], made["currency"], made["notes"]) == ("draft", "KES", None)
    assert made["valid_until"] == str(TODAY + timedelta(days=30))
    assert made["annual_discount_pct"] == "15.00"
    assert (made["company"]["name"], made["can_edit"]) == ("Savanna Tours", True)
    assert made["lines"][0]["unit_price"] == "2431.00"
    deal = db.get(Deal, deal.id)
    assert deal.stage == "proposal_quote"
    assert notes(deal) == [f"Created quote {made['quote_number']}"]
    actions = [
        row.action for row in db.query(AuditEvent).filter_by(entity_id=made["id"])
    ]
    assert actions == ["created"]


def test_the_deal_keeps_its_value_when_asked_or_in_another_currency(db, rep, deal):
    make_sales_quote(db, rep, deal, PREMIUM, update_deal_value=False)
    make_sales_quote(db, rep, deal, PREMIUM, currency="USD")
    make_sales_quote(db, rep, deal, ("Onboarding", 1))
    assert deal.value == D("11880.00")


def test_a_later_stage_stays(db, rep, deal):
    DealService(db, current_user=rep).move(deal.id, DealStage.NEGOTIATION)
    make_sales_quote(db, rep, deal, PREMIUM)
    assert deal.stage == "negotiation"


def test_numbers_are_shared_with_business_central(db, rep):
    deal = make_deal(db, rep, make_customer(db), currency="KES")
    first = make_sales_quote(db, rep, deal, PREMIUM)
    synced = make_synced_quote(db, rep, deal, PREMIUM)
    last = make_sales_quote(db, rep, deal, PREMIUM)
    numbers = [first.quote_number, synced.quote_number, last.quote_number]
    assert [int(number[-3:]) for number in numbers] == [1, 3, 4]


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"lines": []}, 422),
        ({"quantity": 0}, 422),
        ({"discountPct": 101}, 422),
        ({"productId": "00000000-0000-0000-0000-000000000000"}, 400),
        ({"billing": "once"}, 400),
        ({"validUntil": "2020-01-01"}, 400),
        ({"currency": "EUR"}, 400),
        ({"dealId": "00000000-0000-0000-0000-000000000000"}, 404),
    ],
)
def test_a_bad_quote_is_refused(rep, deal, products, call, change, status):
    wanted = body(deal, line(products["Business Premium"]))
    for key, value in change.items():
        target = (
            wanted["lines"][0]
            if key in ("quantity", "discountPct", "productId", "billing")
            else wanted
        )
        target[key] = value
    call(rep, "POST", status=status, json=wanted)


def test_a_draft_is_saved_again_at_todays_prices(db, rep, deal, products, call):
    quote = make_sales_quote(db, rep, deal, PREMIUM)
    products["Business Premium"].prices[0].price = D("3000")
    products["Business Premium"].status = "inactive"
    db.commit()
    # Nothing moves until someone saves.
    assert call(rep, "GET", f"/{quote.id}")["lines"][0]["list_price"] == "2860.00"
    change = {"lines": [line(products["Business Premium"], 10, billing="monthly")]}
    saved = call(rep, "PUT", f"/{quote.id}?expectedVersion=1", json=change)
    assert (saved["annual_total"], saved["version"]) == ("360000.00", 2)
    assert len(saved["lines"]) == 1
    call(rep, "PUT", f"/{quote.id}?expectedVersion=1", status=409, json=change)
    # A product no longer sold stays on this quote, and is not added to a new one.
    preview = {"currency": "KES", **change}
    call(rep, "POST", "/preview", status=400, json=preview)
    priced = call(rep, "POST", "/preview", json={**preview, "quoteId": str(quote.id)})
    assert priced["total"] == "360000.00"
    call(rep, "POST", status=400, json=body(deal, *change["lines"]))


def test_only_a_draft_is_changed_or_deleted(db, rep, deal, products, call):
    quote = make_sales_quote(db, rep, deal, PREMIUM)
    number = quote.quote_number
    call(rep, "POST", f"/{quote.id}/mark-sent")
    change = {"lines": [line(products["Teams Phone"])]}
    call(rep, "PUT", f"/{quote.id}?expectedVersion=2", status=400, json=change)
    manager = make_person(db, "Joy", "Nduta", role="manager")
    call(manager, "DELETE", f"/{quote.id}", status=400)

    copy = call(rep, "POST", f"/{quote.id}/duplicate", status=201)
    assert (copy["status"], copy["total"]) == ("draft", "1750320.00")
    assert copy["quote_number"] != number
    # Deleting is for good, so a member, even its author, is refused.
    call(rep, "DELETE", f"/{copy['id']}", status=403)
    call(manager, "DELETE", f"/{copy['id']}", status=204)
    call(rep, "GET", f"/{copy['id']}", status=404)
    assert db.query(SalesQuoteLine).count() == 1


def test_a_closed_deal_is_not_quoted(db, rep, deal, products, call):
    quote = make_sales_quote(db, rep, deal, PREMIUM)
    DealService(db, current_user=rep).close(deal.id, DealCloseRequest(result="won"))
    call(rep, "POST", status=400, json=body(deal, line(products["Teams Phone"])))
    call(rep, "POST", f"/{quote.id}/duplicate", status=400)
    assert call(rep, "GET", f"/{quote.id}")["can_duplicate"] is False


def test_deleting_a_deal_takes_its_drafts_and_no_more(db, rep, deal):
    service = DealService(db, current_user=rep)
    draft = make_sales_quote(db, rep, deal, PREMIUM)
    sent = make_sales_quote(db, rep, deal, PREMIUM)
    SalesQuoteService(db, current_user=rep).mark_sent(sent.id)
    with pytest.raises(BadRequestException, match="no longer a draft"):
        service.delete(deal.id)
    assert db.get(SalesQuote, draft.id) is not None

    other = make_deal(db, rep, deal.company, currency="KES")
    make_sales_quote(db, rep, other, PREMIUM)
    service.delete(other.id)
    assert db.query(SalesQuote).filter_by(deal_id=other.id).count() == 0


def test_the_deals_company_and_currency_are_locked_by_a_quote(db, rep, deal, client):
    make_sales_quote(db, rep, deal, PREMIUM)
    db.commit()
    response = client.put(
        f"/api/v1/deals/{deal.id}?expectedVersion={deal.version}",
        headers=auth_headers(rep),
        json={"currency": "USD"},
    )
    assert response.status_code == 400, response.text


# Status


def test_sent_then_accepted_moves_the_deal_to_negotiation(db, rep, deal, call):
    quote = make_sales_quote(db, rep, deal, PREMIUM)
    call(rep, "POST", f"/{quote.id}/accept", status=400)
    assert call(rep, "POST", f"/{quote.id}/mark-sent")["sent_at"]
    call(rep, "POST", f"/{quote.id}/mark-sent", status=400)
    answered = call(rep, "POST", f"/{quote.id}/accept")
    assert (answered["status"], bool(answered["answered_at"])) == ("accepted", True)
    call(rep, "POST", f"/{quote.id}/decline", status=400)
    deal = db.get(Deal, deal.id)
    assert deal.stage == "negotiation"
    number = quote.quote_number
    assert notes(deal)[1:] == [
        f"Quote {number} marked as sent",
        f"Quote {number} marked as accepted",
    ]


def test_declined_leaves_the_deal_where_it_is(db, rep, deal, call):
    quote = make_sales_quote(db, rep, deal, PREMIUM)
    call(rep, "POST", f"/{quote.id}/mark-sent")
    assert call(rep, "POST", f"/{quote.id}/decline")["status"] == "declined"
    assert db.get(Deal, deal.id).stage == "proposal_quote"
    call(rep, "POST", f"/{quote.id}/sync", status=400)


def test_expired_is_worked_out_and_a_late_yes_still_counts(db, rep, deal, call):
    draft = make_sales_quote(db, rep, deal, PREMIUM)
    sent = make_sales_quote(db, rep, deal, PREMIUM)
    SalesQuoteService(db, current_user=rep).mark_sent(sent.id)
    for quote in (draft, sent):
        quote.quote_date = TODAY - timedelta(days=40)
        quote.valid_until = TODAY - timedelta(days=1)
    assert call(rep, "GET", f"/{draft.id}")["status"] == "expired"
    assert call(rep, "GET", "/counts") == {
        "all": 2,
        "draft": 0,
        "sent": 0,
        "expired": 2,
        "accepted": 0,
        "declined": 0,
        "synced": 0,
    }
    assert len(call(rep, "GET", "?status=expired")["items"]) == 2
    assert call(rep, "GET", "?status=draft")["items"] == []
    call(rep, "POST", f"/{draft.id}/mark-sent", status=400)
    assert call(rep, "POST", f"/{sent.id}/accept")["status"] == "accepted"


# Business Central


def test_sync_makes_a_customer_and_one_draft_however_often(db, rep, call):
    company = make_company(
        db,
        currency="KES",
        contact="Amina Yusuf Ali",
        email="amina@savanna.example",
        phone="+254720114221",
        city="Nairobi",
        industry="Travel",
        owner_id=rep.id,
    )
    deal = make_deal(db, rep, company, currency="KES")
    quote = accepted(
        db, rep, deal, ("Business Standard", 85), ("Email migration", 85), notes="Hi"
    )
    first = call(rep, "POST", f"/{quote.id}/sync")
    assert first["status"] == "synced"
    again = call(rep, "POST", f"/{quote.id}/sync")
    assert again["synced_quote"] == first["synced_quote"]
    assert again["version"] == first["version"]

    (draft,) = db.query(Quote).all()
    assert str(draft.id) == first["synced_quote"]["id"]
    assert (draft.status, draft.currency, draft.deal_id) == ("draft", "KES", deal.id)
    assert (draft.rfq_rfp_number, draft.notes) == (quote.quote_number, "Hi")
    assert draft.due_date == quote.valid_until
    seats, service = draft.line_items
    assert (seats.quantity, seats.unit_price) == (85, D("18564.00"))
    assert seats.description == "Annual billing (-15%), per user for 12 months"
    assert (service.quantity, service.unit_price) == (85, D("2500.00"))
    # The net is the quote's total; VAT is added on top.
    assert draft.subtotal == quote.total == D("1790440.00")
    assert draft.tax_total == D("286470.40")

    (customer,) = db.query(Customer).all()
    assert db.get(Deal, deal.id).company.customer_id == customer.id
    assert (customer.company_name, customer.email) == (
        "Savanna Tours",
        "amina@savanna.example",
    )
    assert (customer.first_name, customer.last_name) == ("Amina", "Yusuf Ali")
    assert (customer.country, customer.currency, customer.industry) == (
        "KE",
        "KES",
        None,
    )
    assert notes(db.get(Deal, deal.id))[-1] == (
        f"Synced {quote.quote_number} to Business Central as {draft.quote_reference}"
    )


def test_sync_bills_a_customer_in_the_quotes_currency(db, rep, call):
    customer = make_customer(db, currency="KES", primary_currency="KES")
    deal = make_deal(db, rep, customer, currency="USD")
    quote = accepted(db, rep, deal, ("Microsoft 365 E3", 25))
    call(rep, "POST", f"/{quote.id}/sync")
    (draft,) = db.query(Quote).all()
    assert (draft.customer_id, draft.currency) == (customer.id, "USD")
    # Exports are zero-rated, so the total is the net.
    assert draft.total_due == D("9180.00")
    assert db.get(Customer, customer.id).currency == "KES"
    profile = next(p for p in customer.billing_profiles if p.currency == "USD")
    assert profile.synced
    QuoteService(db).mark_as_sent(draft.id)
    invoice = db.get(
        Invoice, QuoteService(db).convert_to_invoice(draft.id)["invoice_id"]
    )
    assert (invoice.currency, invoice.total_due) == ("USD", D("9180.00"))


def test_a_synced_quote_becomes_an_invoice(db, rep):
    deal = make_deal(db, rep, make_company(db, currency="USD"), currency="USD")
    draft = make_synced_quote(db, rep, deal, ("Microsoft 365 E3", 25))
    service = QuoteService(db)
    service.mark_as_sent(draft.id)
    service.convert_to_invoice(draft.id)
    db.refresh(draft)
    assert draft.status == "invoiced"


def test_free_lines_are_left_out_and_a_free_quote_is_not_synced(db, rep, deal, call):
    free = ("Onboarding", 1, {"discount_pct": 100})
    quote = accepted(db, rep, deal, PREMIUM, free)
    call(rep, "POST", f"/{quote.id}/sync")
    assert [item.item_name for item in db.query(Quote).one().line_items] == [
        "Business Premium"
    ]
    nothing = accepted(db, rep, deal, free)
    call(rep, "POST", f"/{nothing.id}/sync", status=400)


def test_a_late_sync_gets_a_new_valid_until_date(db, rep, deal, call):
    quote = accepted(db, rep, deal, PREMIUM)
    quote.quote_date = quote.valid_until = TODAY - timedelta(days=1)
    call(rep, "POST", f"/{quote.id}/sync")
    assert db.query(Quote).one().due_date == TODAY + timedelta(days=30)


def test_a_company_that_is_already_a_customer_must_be_linked_first(db, rep, deal, call):
    make_customer(db, "savanna tours")
    quote = accepted(db, rep, deal, PREMIUM)
    answer = call(rep, "POST", f"/{quote.id}/sync", status=409)
    assert "link the two first" in answer["error"]
    db.rollback()
    assert db.query(Quote).count() == 0
    assert db.get(SalesQuote, quote.id).status == "accepted"


def test_deleting_the_draft_lets_it_be_synced_again(db, rep, deal, call):
    quote = accepted(db, rep, deal, PREMIUM)
    first = call(rep, "POST", f"/{quote.id}/sync")["synced_quote"]["id"]
    QuoteService(db, current_user=rep).delete_quote(first)
    shown = call(rep, "GET", f"/{quote.id}")
    assert (shown["status"], shown["synced_quote"]) == ("accepted", None)
    assert call(rep, "POST", f"/{quote.id}/sync")["synced_quote"]["id"] != first
    assert db.query(Customer).count() == 1


def test_sync_needs_the_customers_and_quotes_modules(db, rep, deal, call):
    quote = accepted(db, rep, deal, PREMIUM)
    db.add(
        OwnerModuleSetting(
            owner_profile_id=FIRST_ORGANISATION_ID, module_key="quotes", enabled=False
        )
    )
    call(rep, "POST", f"/{quote.id}/sync", status=403)
    # The Sales Desk itself works without them.
    call(rep, "GET", f"/{quote.id}")


def test_a_currency_turned_off_stops_new_quotes_and_syncing(db, rep, products, call):
    currencies = [{"code": "KES"}, {"code": "USD"}, {"code": "EUR", "kesRate": "150"}]
    save_settings(db, "currencies", currencies=currencies)
    deal = make_deal(db, rep, make_company(db, currency="EUR"), currency="EUR")
    quote = accepted(db, rep, deal, PREMIUM)
    currencies[2]["enabled"] = False
    save_settings(db, "currencies", currencies=currencies)
    call(rep, "POST", f"/{quote.id}/sync", status=400)
    call(rep, "POST", f"/{quote.id}/duplicate", status=400)
    call(rep, "POST", "/preview", status=400, json={"currency": "EUR", "lines": []})


# Lists


def test_list_filters_and_the_companys_counts(db, rep, deal, products, client, call):
    grace = make_person(db, "Grace", "Njeri")
    other = make_deal(
        db, grace, make_company(db, "Acacia Clinic", currency="USD"), name="E3 for all"
    )
    first = make_sales_quote(db, rep, deal, PREMIUM)
    SalesQuoteService(db, current_user=rep).mark_sent(first.id)
    second = make_sales_quote(db, rep, other, ("Microsoft 365 E3", 5))

    def found(query):
        items = call(rep, "GET", query)["items"]
        return [item["quote_number"] for item in items]

    assert found("") == [second.quote_number, first.quote_number]
    for query, expected in (
        (f"?dealId={deal.id}", first),
        (f"?companyId={other.company_id}", second),
        (f"?ownerId={grace.id}", second),
        (f"?productId={products['Business Premium'].id}", first),
        ("?currency=USD", second),
        ("?search=acacia", second),
        ("?search=E3 for", second),
        (f"?search={first.quote_number}", first),
        ("?status=sent", first),
    ):
        assert found(query) == [expected.quote_number], query
    call(rep, "GET", "?currency=XXX", status=422)
    assert call(rep, "GET", "/counts?search=acacia")["all"] == 1
    company = client.get(
        f"/api/v1/sales-desk/companies/{deal.company_id}", headers=auth_headers(rep)
    ).json()
    assert (company["quote_count"], company["quotes_awaiting_reply"]) == (1, 1)


# Separation


def test_another_organisation_reaches_nothing(db, rep, deal, products, call):
    quote = accepted(db, rep, deal, PREMIUM)
    db.commit()
    beta = create_organisation(db, "Beta", "beta")
    join(db, rep, beta)
    inside = {"organisation": beta.id}
    with tenancy.organisation_scope(beta.id, db):
        theirs = make_deal(db, rep, make_company(db, "Beta Co"), currency="USD")
        db.commit()
        # Another organisation's product is no product here.
        mixed = body(theirs, line(products["Business Premium"]))
        theirs_id = theirs.id
    assert call(rep, "GET", **inside)["items"] == []
    assert call(rep, "GET", "/counts", **inside)["all"] == 0
    for method, path in (
        ("GET", ""),
        ("DELETE", ""),
        ("POST", "/mark-sent"),
        ("POST", "/accept"),
        ("POST", "/decline"),
        ("POST", "/duplicate"),
        ("POST", "/sync"),
    ):
        call(rep, method, f"/{quote.id}{path}", status=404, **inside)
    call(rep, "POST", status=400, json=mixed, **inside)
    call(
        rep,
        "POST",
        status=404,
        json=body(deal, line(products["Business Premium"])),
        **inside,
    )
    assert theirs_id


def test_the_database_refuses_a_deal_of_another_organisation(db, rep, deal):
    quote = make_sales_quote(db, rep, deal, PREMIUM)
    db.commit()
    values = {
        "deal_id": quote.deal_id,
        "quote_number": "QTE-1",
        "currency": "KES",
        "quote_date": TODAY,
        "valid_until": TODAY,
        "annual_discount_pct": 0,
        "list_total": 0,
        "annual_total": 0,
        "one_off_total": 0,
    }
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        db.add(SalesQuote(**values))
        with pytest.raises(IntegrityError, match="fk_sales_quotes_deal"):
            db.flush()
        db.rollback()


def test_signing_in_is_needed(client):
    for method, path in (("GET", ""), ("GET", "/counts"), ("POST", "/preview")):
        assert client.request(method, f"{API}{path}").status_code == 401
