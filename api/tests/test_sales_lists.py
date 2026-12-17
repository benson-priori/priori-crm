"""What the customer, quote and invoice lists show, total and export."""

from decimal import Decimal as D
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.common.document_email import DocumentMailer
from app.common.email_outbox import EmailedDocument
from app.common.exceptions import BadRequestException, ConflictException
from app.common.pagination import PaginationParams
from app.constants.enums import InvoiceStatus, UserRole
from app.modules.auth.models import User
from app.modules.customers.schemas import BillingProfileCreate
from app.modules.customers.service import CustomerService
from app.modules.invoices.schemas import InvoiceFilterParams
from app.modules.invoices.service import InvoiceService
from app.modules.quotes.service import QuoteService
from tests.conftest import auth_headers
from tests.sales_helpers import day, line, make_customer, make_invoice, make_quote, pay
from tests.test_organisation_currencies import EUR, KES, USD, admin, save  # noqa: F401

PAGE = PaginationParams(page=1, per_page=50, with_total=True)


@pytest.fixture
def customer(db):
    """Billed in shillings and in dollars, as every new customer is."""
    return make_customer(db, "Amani Stores")


@pytest.fixture
def member(db) -> dict[str, str]:
    user = User(
        email="member@lists.test",
        password_hash="x",
        first_name="Ada",
        last_name="Obi",
        role=UserRole.MEMBER.value,
    )
    db.add(user)
    db.commit()
    return auth_headers(user)


# Totals


def test_invoice_totals_keep_currencies_and_credit_apart(db, customer):
    make_invoice(db, customer, sent=True, dated=-9, due=-1)
    pay(db, make_invoice(db, customer, sent=True), "130.00")
    pay(db, make_invoice(db, customer, sent=True), "40.00")
    make_invoice(db, customer)
    make_invoice(db, customer, sent=True, currency="USD", lines=[line("7.00")])
    cancelled = make_invoice(db, customer, sent=True)
    service = InvoiceService(db)
    service.cancel_invoice(cancelled.id)

    shillings, dollars = service.get_totals()
    assert shillings.model_dump() == {
        "currency": "KES",
        "outstanding": D("160.00"),
        "outstanding_count": 2,
        "overdue": D("100.00"),
        "overdue_count": 1,
        "credit": D("30.00"),
        "draft": D("100.00"),
        "draft_count": 1,
    }
    assert (dollars.currency, dollars.outstanding) == ("USD", D("7.00"))
    assert service.get_totals(InvoiceFilterParams(currency="USD")) == [dollars]
    stranger = InvoiceFilterParams(customer_id=make_customer(db).id)
    assert service.get_totals(stranger) == []


def test_invoice_totals_and_counts_follow_the_lists_filters(db, customer):
    late = make_invoice(db, customer, sent=True, dated=-9, due=-3)
    make_invoice(db, customer, sent=True, dated=-9, due=5)
    make_invoice(db, customer, sent=True, dated=-1)
    service = InvoiceService(db)

    def outstanding(**filters):
        rows = service.get_totals(InvoiceFilterParams(**filters))
        return sum((row.outstanding for row in rows), D("0"))

    assert outstanding(date_to=day(-5)) == D("200.00")
    assert outstanding(due_date_to=day(-1)) == D("100.00")
    assert outstanding(search=late.invoice_number) == D("100.00")
    overdue = InvoiceFilterParams(
        statuses=[InvoiceStatus.OVERDUE], date_to=day(-5), as_of=day(0)
    )
    assert outstanding(**overdue.model_dump()) == D("100.00")
    # The tabs keep their counts when one of them is open.
    counts = service.get_status_counts(overdue)
    assert (counts.all, counts.overdue) == (2, 1)


def test_quote_totals_by_status(db, customer):
    service = QuoteService(db)
    make_quote(db, customer)
    make_quote(db, customer, dated=-9, valid=-1)
    service.mark_as_sent(make_quote(db, customer).id)
    accepted = service.mark_as_sent(make_quote(db, customer).id)
    service.approve_quote(accepted.id)
    make_quote(db, customer, currency="USD")

    shillings, dollars = service.get_totals()
    assert (shillings.draft, shillings.sent) == (D("100.00"), D("100.00"))
    assert (shillings.approved, shillings.approved_count) == (D("100.00"), 1)
    assert shillings.invoiced == D("0.00")
    assert dollars.draft_count == 1
    assert service.get_status_counts(currency="KES").all == 4
    assert service.get_status_counts(customer_id=make_customer(db).id).all == 0


def test_a_customers_credit_is_its_own_figure(db, customer):
    pay(db, make_invoice(db, customer, sent=True), "130.00")
    make_invoice(db, customer, sent=True)
    [own] = CustomerService(db).get_financial_summaries(customer)
    assert (own.credit, own.total_unpaid) == (D("30.00"), D("100.00"))


# Lists and exports


def test_lists_say_how_the_last_email_did(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    quote = make_quote(db, customer)
    for kind, document in (
        (EmailedDocument.INVOICE, invoice),
        (EmailedDocument.QUOTE, quote),
    ):
        DocumentMailer(db, None).queue(
            kind,
            document.id,
            number="X",
            recipient="buyer@example.com",
            subject="Subject",
            body="Body",
            attach_pdf=False,
        )
    [shown] = InvoiceService(db).list_invoices(PAGE).items
    assert shown.email_status == "queued"
    [shown] = QuoteService(db).list_quotes(PAGE).items
    assert shown.email_status == "queued"


@pytest.mark.parametrize("kind", ["invoices", "quotes"])
def test_an_export_has_the_rows_of_the_list(client, db, customer, member, kind):
    make = {"invoices": make_invoice, "quotes": make_quote}[kind]
    late = {"due": 60} if kind == "invoices" else {"valid": 60}
    make(db, customer)
    make(db, customer, **late)
    make(db, customer, currency="USD")
    make(db, make_customer(db, "Baraka Traders"))
    db.commit()

    for query, expected in (
        ({}, 4),
        ({"search": "baraka"}, 1),
        ({"currency": "USD"}, 1),
        ({"dueDateFrom": str(day(45))}, 1),
        ({"statuses": ["draft", "sent"], "customerId": str(customer.id)}, 3),
        ({"statuses": ["sent"]}, 0),
    ):
        shown = client.get(
            f"/api/v1/{kind}", params={**query, "withTotal": True}, headers=member
        ).json()
        assert shown["metadata"]["total"] == expected, query
        file = client.get(f"/api/v1/{kind}/export/excel", params=query, headers=member)
        sheet = load_workbook(BytesIO(file.content)).worksheets[0]
        numbers = [
            cell
            for row in sheet.iter_rows(values_only=True)
            for cell in row[:1]
            if str(cell).startswith(("INV-", "QT", "QUO", "QUOTE"))
        ]
        assert len(numbers) == expected, query


def test_the_api_gives_the_totals(client, db, customer, member):
    make_invoice(db, customer, sent=True)
    make_quote(db, customer)
    db.commit()
    [row] = client.get("/api/v1/invoices/totals", headers=member).json()
    assert (row["currency"], row["outstanding"]) == ("KES", "100.00")
    [row] = client.get("/api/v1/quotes/totals", headers=member).json()
    assert (row["draft"], row["draft_count"]) == ("100.00", 1)


def test_a_document_says_what_its_discount_comes_to(client, db, customer, member):
    discount = {"discount_type": "percentage", "discount_percentage": D("12.5")}
    for kind, document in (
        ("invoices", make_invoice(db, customer, **discount)),
        ("quotes", make_quote(db, customer, **discount)),
    ):
        db.commit()
        shown = client.get(f"/api/v1/{kind}/{document.id}", headers=member).json()
        assert (shown["discount_value"], shown["total_due"]) == ("12.50", "87.50")


# Billing profiles


def test_a_profile_can_be_added_in_another_currency(client, db, member, save):  # noqa: F811
    customer = make_customer(db)
    save(KES, USD, EUR)
    db.commit()
    path = f"/api/v1/customers/{customer.id}/profiles"
    added = client.post(
        path,
        headers=member,
        json={"currency": "EUR", "paymentTerms": "14 days", "creditLimit": "500.00"},
    )
    assert added.status_code == 201, added.text
    body = added.json()
    assert (body["currency"], body["payment_terms"]) == ("EUR", "14 days")
    assert body["credit_limit"] == "500.00"
    assert body["tax_treatment"]
    again = client.post(path, headers=member, json={"currency": "EUR"})
    assert again.status_code == 409


def test_a_profile_needs_a_currency_in_use_and_missing_once(db, customer):
    service = CustomerService(db)
    with pytest.raises(ConflictException):
        service.add_profile(customer.id, BillingProfileCreate(currency="KES"))
    with pytest.raises(BadRequestException, match="not turned on"):
        service.add_profile(customer.id, BillingProfileCreate(currency="JPY"))
