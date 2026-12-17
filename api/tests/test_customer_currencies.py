"""A customer billed in more than one currency: nothing is ever added up."""

from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.common import tenancy
from app.common.exceptions import BadRequestException
from app.common.pagination import PaginationParams
from app.common.reporting_time import reporting_date
from app.common.statement import StatementRange
from app.constants.enums import CustomerStatus
from app.modules.customers import billing
from app.modules.customers.schemas import BillingProfileUpdate, CustomerUpdate
from app.modules.customers.service import CustomerService
from app.modules.invoices.schemas import InvoiceUpdate
from app.modules.invoices.service import InvoiceService
from app.modules.quotes.service import QuoteService
from tests.conftest import create_organisation
from tests.sales_helpers import (
    day,
    line,
    make_customer,
    make_invoice,
    make_quote,
    pay,
)
from tests.test_customer_statement import headers, pdf_text, sheet_rows  # noqa: F401
from tests.test_organisation_currencies import KES, USD, admin, save  # noqa: F401


@pytest.fixture
def customer(db):
    """Their own currency is shillings; they also have a dollar profile."""
    return make_customer(db)


def billed(db, customer, currency, amount, **values):
    return make_invoice(
        db, customer, sent=True, currency=currency, lines=[line(amount)], **values
    )


def owed(db, customer) -> dict:
    return billing.balances(db, customer.id)[customer.id]


# Balances


def test_each_currency_has_its_own_balance(db, customer):
    billed(db, customer, "KES", "1000.00")
    dollars = billed(db, customer, "USD", "50.00")
    assert owed(db, customer) == {"KES": D("1000.00"), "USD": D("50.00")}
    assert customer.balance == D("1000.00")

    pay(db, dollars, "20.00")
    assert owed(db, customer) == {"KES": D("1000.00"), "USD": D("30.00")}
    assert customer.balance == D("1000.00")

    # Paying too much in one currency does not settle the other.
    pay(db, dollars, "500.00")
    assert owed(db, customer) == {"KES": D("1000.00")}


def test_a_cancelled_or_draft_invoice_is_not_owed(db, customer):
    make_invoice(db, customer, currency="USD")
    cancelled = billed(db, customer, "USD", "50.00")
    InvoiceService(db).cancel_invoice(cancelled.id)
    assert owed(db, customer) == {}


def test_the_list_shows_and_finds_what_is_owed_in_another_currency(db, customer):
    service = CustomerService(db)
    both, settled = make_customer(db), make_customer(db)
    billed(db, customer, "USD", "50.00")
    billed(db, both, "USD", "7.00")
    billed(db, both, "KES", "9.00")

    page = service.list_customers(PaginationParams(page=1, per_page=10))
    listed = {c.id: [(b.currency, b.balance) for b in c.balances] for c in page.items}
    assert listed == {
        customer.id: [("USD", D("50.00"))],
        both.id: [("KES", D("9.00")), ("USD", D("7.00"))],
        settled.id: [],
    }
    owing = service.list_customers(
        PaginationParams(page=1, per_page=10, with_total=True), status="owing"
    )
    assert {c.id for c in owing.items} == {customer.id, both.id}
    assert service.get_status_counts().owing == 2


def test_owing_in_another_currency_blocks_deactivating(db, customer):
    service = CustomerService(db)
    billed(db, customer, "USD", "50.00")
    with pytest.raises(BadRequestException, match=r"balance of USD 50\.00\."):
        service.deactivate(customer.id)
    billed(db, customer, "KES", "9.00")
    warnings = service.check_delete_eligibility(customer.id)["warnings"]
    assert "Customer has outstanding balance: KES 9.00 and USD 50.00" in warnings
    assert service.deactivate(customer.id, force=True).status == CustomerStatus.INACTIVE


def test_another_organisation_owes_nothing_here(db, customer):
    billed(db, customer, "USD", "50.00")
    db.commit()
    other = create_organisation(db, "Other Ltd", "other")
    with tenancy.organisation_scope(other.id, db):
        assert billing.balances(db, customer.id) == {}
        assert list(db.scalars(billing.owing_customer_ids())) == []


# Documents


def test_a_quote_converts_in_its_currency_and_on_its_terms(db, customer):
    service = CustomerService(db)
    for currency, terms in (("KES", "14 days"), ("USD", "45 days")):
        profile = service._get_profile(customer.id, currency)
        service.update_profile(
            customer.id,
            currency,
            BillingProfileUpdate(payment_terms=terms),
            profile.version,
        )
    service.sync_all_profiles(customer.id)
    quotes = QuoteService(db)
    quote = make_quote(db, customer, currency="USD")
    quotes.mark_as_sent(quote.id)

    invoice = InvoiceService(db).get_by_id(
        quotes.convert_to_invoice(quote.id)["invoice_id"]
    )

    assert (invoice.currency, invoice.total_due) == ("USD", D("100.00"))
    assert invoice.due_date == reporting_date() + timedelta(days=45)
    copy = InvoiceService(db).duplicate_invoice(invoice.id)
    copied = InvoiceService(db).get_by_id(copy.new_invoice_id)
    assert (copied.currency, copied.due_date) == ("USD", invoice.due_date)
    assert customer.currency == "KES"


def test_a_currency_turned_off_takes_no_new_invoice_but_can_be_paid(
    db,
    customer,
    save,  # noqa: F811
):
    invoice = billed(db, customer, "USD", "50.00")
    db.commit()
    save(KES, {**USD, "enabled": False})
    for make in (make_invoice, make_quote):
        with pytest.raises(BadRequestException, match="not turned on"):
            make(db, customer, currency="USD")
    pay(db, invoice, "50.00")
    assert owed(db, customer) == {}


def test_editing_keeps_the_currency(db, customer):
    invoice = make_invoice(db, customer, currency="USD")
    service = InvoiceService(db)
    service.update(
        invoice.id, InvoiceUpdate(notes="x", currency="USD"), invoice.version
    )
    assert (invoice.currency, invoice.notes) == ("USD", "x")
    with pytest.raises(BadRequestException, match="is in USD"):
        service.update(invoice.id, InvoiceUpdate(currency="KES"), invoice.version)


def test_the_customers_own_currency_stays_fixed(db, customer):
    make_invoice(db, customer, currency="USD")
    with pytest.raises(BadRequestException, match="Cannot change currency"):
        CustomerService(db).update(
            customer.id, CustomerUpdate(currency="USD"), customer.version
        )


# Statement


@pytest.fixture
def two_currencies(db, customer):
    """Shillings: 1,000 owed. Dollars: 80 late, 30 of it paid, 5 overpaid."""
    billed(db, customer, "KES", "1000.00", dated=-20)
    late = billed(db, customer, "USD", "80.00", dated=-40, due=-10)
    pay(db, late, "30.00", dated=-5)
    over = billed(db, customer, "USD", "10.00", dated=-15)
    pay(db, over, "15.00", dated=-15)
    db.commit()
    return customer


def test_a_section_per_currency_each_with_its_own_figures(db, two_currencies):
    result = CustomerService(db).generate_statement(two_currencies.id)
    shillings, dollars = result.sections

    assert (shillings.currency, dollars.currency) == ("KES", "USD")
    assert shillings.summary.balance_due == D("1000.00")
    assert shillings.overdue_amount == shillings.customer_credit == 0
    assert dollars.summary.invoiced_amount == D("90.00")
    assert dollars.summary.amount_paid == D("45.00")
    assert dollars.summary.balance_due == dollars.overdue_amount == D("45.00")
    assert dollars.customer_credit == D("5.00")
    assert [i.balance for i in dollars.outstanding_invoices] == [D("50.00")]
    assert dollars.ageing.days_1_30 == D("50.00")
    assert shillings.reconciled and dollars.reconciled
    assert "Payment Received — USD 30.00 for" in dollars.transactions[-1].description
    assert result.row_count == 2 + 5


def test_a_currency_with_nothing_to_show_is_left_out(db, customer):
    service = CustomerService(db)

    def shown(start: int, end: int) -> list[str]:
        result = service.generate_statement(customer.id, day(start), day(end))
        return [section.currency for section in result.sections]

    assert shown(-60, 0) == ["KES"]  # one empty section
    invoice = billed(db, customer, "USD", "50.00", dated=-30)
    assert shown(-60, -40) == ["KES"]
    assert shown(-60, 0) == ["USD"]
    assert shown(-10, 0) == ["USD"]  # only the opening balance
    pay(db, invoice, "50.00", dated=-20)
    assert shown(-10, 0) == ["KES"]


def test_pdf_and_excel_show_both_accounts(db, two_currencies):
    service = CustomerService(db)
    text = pdf_text(service.generate_statement_pdf(two_currencies.id)[0])
    for expected in (
        "Currencies KES, USD",
        "Account in KES",
        "Account in USD",
        "All amounts in KES",
        "All amounts in USD",
        "KES 1,000.00",
        "USD 45.00",
        "of which USD 45.00 is overdue",
    ):
        assert expected in text, expected
    assert "1,045.00" not in text

    rows = sheet_rows(service.generate_statement_excel(two_currencies.id)[0])
    assert [row for row in rows if row[:1] == ["Currency"]] == [
        ["Currency", "KES"],
        ["Currency", "USD"],
    ]
    assert [row for row in rows if row[:1] == ["Balance due"]] == [
        ["Balance due", 1000],
        ["Balance due", 45],
    ]


def test_a_statement_can_be_of_one_currency_only(db, two_currencies):
    service = CustomerService(db)
    both = service.generate_statement(two_currencies.id)
    only = service.generate_statement(two_currencies.id, currency="USD")
    assert only.sections == both.sections[1:]
    assert only.statement_number == f"{both.statement_number}-USD"

    # Its whole history starts with its own first entry.
    every = service.generate_statement(two_currencies.id, preset=StatementRange.ALL)
    shillings = service.generate_statement(
        two_currencies.id, preset=StatementRange.ALL, currency="KES"
    )
    assert (every.period_start, shillings.period_start) == (day(-40), day(-20))

    # One without any activity is an empty account, not somebody else's.
    (empty,) = service.generate_statement(two_currencies.id, currency="EUR").sections
    assert (empty.currency, empty.summary.balance_due) == ("EUR", 0)
    assert len(empty.transactions) == 1


# HTTP


def test_every_form_of_the_statement_takes_the_currency(
    client,
    headers,  # noqa: F811
    two_currencies,
):
    url = f"/api/v1/customers/{two_currencies.id}/statement"

    def get(path="", currency="USD"):
        return client.get(
            f"{url}{path}", headers=headers, params={"currency": currency}
        )

    assert [s["currency"] for s in get().json()["sections"]] == ["USD"]
    pdf, excel = get("/pdf"), get("/excel")
    assert '-USD.pdf"' in pdf.headers["content-disposition"]
    assert "_USD_" in excel.headers["content-disposition"]
    text = pdf_text(pdf.content)
    assert "USD 45.00" in text and "1,000.00" not in text
    rows = sheet_rows(excel.content)
    assert [row for row in rows if row[:1] == ["Currency"]] == [["Currency", "USD"]]
    draft = get("/email-draft").json()
    assert draft["attachment_name"].endswith("-USD.pdf")
    assert "USD 45.00" in draft["body"] and "KES" not in draft["body"]
    for path in ("", "/pdf", "/excel", "/email-draft"):
        assert get(path, currency="usd").status_code == 422


def test_the_customer_page_has_figures_per_currency(
    db,
    client,
    headers,  # noqa: F811
    two_currencies,
):
    url = f"/api/v1/customers/{two_currencies.id}"
    body = client.get(url, headers=headers).json()
    figures = [
        (f["currency"], f["total_unpaid"], f["overdue"], f["total_paid"])
        for f in body["financial_summaries"]
    ]
    assert [(c, D(u), D(o), D(p)) for c, u, o, p in figures] == [
        ("KES", D("1000"), D("0"), D("0")),
        ("USD", D("50"), D("50"), D("45")),
    ]
    assert {i["currency"] for i in body["recent_invoices"]} == {"KES", "USD"}
    alone = client.get(f"{url}/financial-summary", headers=headers).json()
    assert alone == body["financial_summaries"]
    new = make_customer(db)
    db.commit()
    body = client.get(f"/api/v1/customers/{new.id}", headers=headers).json()
    assert [f["currency"] for f in body["financial_summaries"]] == ["KES"]
