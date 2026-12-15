"""Customer statement of account (handoff §5.2 and §6): data, PDF and Excel."""

import io
from datetime import date, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.common import tenancy
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.reporting_time import fiscal_quarter_start, reporting_date
from app.common.statement import (
    OpenItem,
    StatementRange,
    open_position,
    resolve_statement_period,
    statement_number,
)
from app.constants.enums import PaymentMethod
from app.modules.auth.models import User
from app.modules.customers.service import CustomerService
from app.modules.invoices.models import Invoice, InvoiceLineItem, Payment
from app.modules.invoices.service import InvoiceService
from app.modules.owner.models import FIRST_ORGANISATION_ID, OwnerProfile
from app.modules.owner.service import OwnerService
from tests.conftest import auth_headers, create_organisation
from tests.sales_helpers import day, line, make_customer, make_invoice, pay

ZERO = Decimal("0.00")


def statement(db, customer, start: int = -365, end: int = 0):
    """The statement from ``start`` to ``end`` days from today."""
    return CustomerService(db).generate_statement(customer.id, day(start), day(end))


def rows(result) -> list[tuple]:
    """(reference, charge, payment, balance) without the opening row."""
    return [
        (t.reference, t.amount, t.payment, t.balance) for t in result.transactions[1:]
    ]


def past_invoice(db, customer, number, dated, due, total, items=("Service",)):
    """A sent invoice with exact dates, which the service may refuse today."""
    total = Decimal(total)
    invoice = Invoice(
        invoice_number=number,
        invoice_reference=number,
        customer_id=customer.id,
        transaction_date=dated,
        due_date=due,
        status="sent",
        currency=customer.currency,
        subtotal=total,
        total_due=total,
        balance_due=total,
        line_items=[
            InvoiceLineItem(
                line_number=position,
                item_name=item,
                description="",
                quantity=Decimal("1"),
                unit_price=total,
                line_total=total,
                tax_type="no_tax",
            )
            for position, item in enumerate(items, start=1)
        ],
    )
    db.add(invoice)
    db.flush()
    return invoice


def past_payment(db, invoice, number, dated, amount):
    db.add(
        Payment(
            invoice_id=invoice.id,
            payment_number=number,
            amount=Decimal(amount),
            payment_date=dated,
            payment_method=PaymentMethod.BANK_TRANSFER,
            reference="TRX-1",
        )
    )
    db.flush()


def pdf_text(content: bytes) -> str:
    pages = PdfReader(io.BytesIO(content)).pages
    return " ".join(" ".join(page.extract_text() for page in pages).split())


# Period


@pytest.mark.no_db
class TestPeriod:
    TODAY = date(2028, 2, 29)

    @pytest.fixture(autouse=True)
    def _today(self, monkeypatch):
        monkeypatch.setattr("app.common.statement.reporting_date", lambda: self.TODAY)
        monkeypatch.setattr(
            "app.modules.statements.schemas.fiscal_quarter_start",
            lambda day, month: fiscal_quarter_start(day, 1),
        )
        monkeypatch.setattr(
            "app.modules.statements.schemas.fiscal_year_start",
            lambda day, month: day.replace(month=1, day=1),
        )

    def resolve(self, preset=None, start=None, end=None):
        return resolve_statement_period(
            preset, start, end, first_activity=lambda end: date(2020, 5, 4)
        )

    @pytest.mark.parametrize(
        ("preset", "expected"),
        [
            (None, (date(2027, 2, 28), TODAY)),
            (StatementRange.LAST_12_MONTHS, (date(2027, 2, 28), TODAY)),
            (StatementRange.THIS_MONTH, (date(2028, 2, 1), TODAY)),
            (StatementRange.LAST_MONTH, (date(2028, 1, 1), date(2028, 1, 31))),
            (StatementRange.THIS_QUARTER, (date(2028, 1, 1), TODAY)),
            (StatementRange.THIS_YEAR, (date(2028, 1, 1), TODAY)),
            (StatementRange.ALL, (date(2020, 5, 4), TODAY)),
        ],
    )
    def test_presets(self, preset, expected):
        assert self.resolve(preset) == expected

    def test_start_defaults_to_the_same_day_a_year_before_the_end(self):
        # A leap day in between must not move it.
        assert self.resolve(end=date(2024, 12, 2))[0] == date(2023, 12, 2)

    def test_dates_are_used_as_given(self):
        days = (date(2026, 1, 1), date(2026, 1, 1))
        assert self.resolve(None, *days) == days
        assert self.resolve(StatementRange.CUSTOM, *days) == days

    @pytest.mark.parametrize(
        ("preset", "start", "end"),
        [
            (None, date(2026, 1, 2), date(2026, 1, 1)),
            (StatementRange.CUSTOM, date(2026, 1, 1), None),
            (StatementRange.THIS_MONTH, date(2026, 1, 1), None),
        ],
    )
    def test_contradictory_dates_are_refused(self, preset, start, end):
        with pytest.raises(BadRequestException):
            self.resolve(preset, start, end)


@pytest.mark.no_db
def test_statement_number_is_the_account_and_the_last_day():
    end = date(2026, 12, 2)
    assert statement_number("SOA", "CUS-0001", end) == "SOA-0001-20261202"
    assert statement_number("SOA", None, end) == "SOA-20261202"


# Ageing and reconciliation


def item(due: date, total="100.00", paid="0.00", reference="INV-1") -> OpenItem:
    return OpenItem("id", reference, due, due, Decimal(total), Decimal(paid))


@pytest.mark.no_db
class TestOpenPosition:
    END = date(2026, 12, 31)

    @pytest.mark.parametrize(
        ("days", "bucket"),
        [
            (-5, "current"),
            (0, "current"),
            (1, "days_1_30"),
            (30, "days_1_30"),
            (31, "days_31_60"),
            (60, "days_31_60"),
            (61, "days_61_90"),
            (90, "days_61_90"),
            (91, "over_90"),
        ],
    )
    def test_ageing_edges(self, days, bucket):
        position = open_position(
            [item(self.END - timedelta(days=days))],
            as_of=self.END,
            closing_balance=Decimal("100.00"),
        )
        filled = {
            name
            for name in position.ageing.__slots__
            if getattr(position.ageing, name) != 0
        }
        assert filled == {bucket}
        assert position.overdue == (ZERO if bucket == "current" else Decimal("100.00"))

    def test_credit_reduces_the_overdue_part(self):
        position = open_position(
            [
                item(self.END - timedelta(days=40), "100.00"),
                item(self.END, "50.00", "80.00"),
            ],
            as_of=self.END,
            closing_balance=Decimal("70.00"),
        )
        assert position.outstanding_total == Decimal("100.00")
        assert position.credit == Decimal("30.00")
        assert position.overdue == Decimal("70.00")
        assert position.reconciled

    def test_an_unexplained_difference_is_flagged(self):
        position = open_position(
            [item(self.END)], as_of=self.END, closing_balance=Decimal("99.99")
        )
        assert not position.reconciled
        assert position.difference == Decimal("-0.01")


# The ledger


def test_same_day_entries_are_invoices_then_payments_by_number(db):
    customer = make_customer(db)
    first = make_invoice(db, customer, sent=True, dated=-3)
    second = make_invoice(db, customer, sent=True, dated=-3)
    earlier = pay(db, second, "10.00", dated=-3)
    later = pay(db, first, "20.00", dated=-3)

    assert [row[0] for row in rows(statement(db, customer))] == [
        first.invoice_number,
        second.invoice_number,
        earlier.payment_number,
        later.payment_number,
    ]


def test_the_first_and_last_day_belong_to_the_period(db):
    customer = make_customer(db)
    for dated in (-11, -10, -5, -4):
        make_invoice(db, customer, sent=True, dated=dated)

    result = statement(db, customer, -10, -5)

    assert result.summary.opening_balance == Decimal("100.00")
    assert [t.date for t in result.transactions[1:]] == [day(-10), day(-5)]
    assert result.summary.balance_due == Decimal("300.00")
    assert len(result.outstanding_invoices) == 3
    assert result.reconciled


def test_drafts_and_cancelled_invoices_never_count(db):
    customer = make_customer(db)
    make_invoice(db, customer, dated=-3)
    cancelled = make_invoice(db, customer, sent=True, dated=-3)
    InvoiceService(db).cancel_invoice(cancelled.id)
    kept = make_invoice(db, customer, sent=True, dated=-2)

    result = statement(db, customer)

    assert [row[0] for row in rows(result)] == [kept.invoice_number]
    assert [i.invoice_number for i in result.outstanding_invoices] == [
        kept.invoice_number
    ]
    # Nor once they lie before the period.
    assert statement(db, customer, 0, 0).summary.opening_balance == Decimal("100.00")


def test_only_the_customers_currency_counts(db):
    customer = make_customer(db)
    make_invoice(db, customer, sent=True, dated=-3)
    other = past_invoice(db, customer, "INV-USD", day(-3), day(3), "900.00")
    other.currency = "USD"
    past_payment(db, other, "PMT-USD", day(-2), "100.00")

    result = statement(db, customer)

    assert result.summary.balance_due == Decimal("100.00")
    assert result.reconciled
    assert statement(db, customer, -1, 0).summary.opening_balance == Decimal("100.00")


def test_balances_are_those_of_the_last_day_whatever_is_paid_later(db):
    customer = make_customer(db)
    invoice = make_invoice(db, customer, sent=True, dated=-30, due=-10)
    pay(db, invoice, "40.00", dated=-20)
    pay(db, invoice, "60.00", dated=-5)

    part_paid = statement(db, customer, -60, -20)
    (open_invoice,) = part_paid.outstanding_invoices
    assert (open_invoice.paid, open_invoice.balance) == (
        Decimal("40.00"),
        Decimal("60.00"),
    )
    assert open_invoice.total == Decimal("100.00")
    assert open_invoice.days_overdue == 0

    on_due_date = statement(db, customer, -60, -10)
    assert on_due_date.ageing.current == Decimal("60.00")
    assert on_due_date.overdue_amount == ZERO
    day_after = statement(db, customer, -60, -9)
    assert day_after.ageing.days_1_30 == Decimal("60.00")
    assert day_after.overdue_amount == Decimal("60.00")

    settled = statement(db, customer)
    assert settled.outstanding_invoices == []
    assert settled.summary.balance_due == ZERO
    assert all(s.reconciled for s in (part_paid, on_due_date, day_after, settled))


def test_an_overpayment_is_credit_and_still_reconciles(db):
    customer = make_customer(db)
    overpaid = make_invoice(db, customer, sent=True, dated=-20, due=-10)
    pay(db, overpaid, "120.00", dated=-15)
    owing = make_invoice(
        db, customer, sent=True, dated=-9, due=-5, lines=[line("500.00")]
    )

    result = statement(db, customer)

    assert [i.invoice_number for i in result.outstanding_invoices] == [
        owing.invoice_number
    ]
    assert result.outstanding_total == Decimal("500.00")
    assert result.customer_credit == Decimal("20.00")
    assert result.summary.balance_due == Decimal("480.00")
    assert result.overdue_amount == Decimal("480.00")
    assert result.ageing.days_1_30 == Decimal("500.00")
    assert result.reconciled

    only_credit = statement(db, customer, -60, -10)
    assert only_credit.summary.balance_due == Decimal("-20.00")
    assert only_credit.customer_credit == Decimal("20.00")
    assert only_credit.overdue_amount == ZERO
    assert only_credit.reconciled


def test_a_payment_dated_before_its_invoice_raises_the_warning(db):
    """Only old records can hold one; the app refuses such dates now."""
    customer = make_customer(db)
    invoice = past_invoice(db, customer, "INV-LATE", day(-5), day(5), "100.00")
    past_payment(db, invoice, "PMT-EARLY", day(-10), "100.00")

    between = statement(db, customer, -60, -7)
    assert not between.reconciled
    assert between.reconciliation_difference == Decimal("-100.00")
    assert statement(db, customer).reconciled


def test_rows_say_what_they_are_and_link_to_the_invoice(db):
    customer = make_customer(db)
    items = [line(), line(), line()]
    invoice = make_invoice(db, customer, sent=True, dated=-3, lines=items)
    payment = pay(
        db,
        invoice,
        "10.00",
        payment_method=PaymentMethod.MOBILE_MONEY,
        reference="QWE123",
    )

    opening, charge, paid = statement(db, customer).transactions

    assert (opening.source_type, opening.invoice_id) == ("opening_balance", None)
    assert charge.source_type == "invoice"
    assert charge.detail == "Service and 2 more items"
    assert charge.invoice_id == paid.invoice_id == invoice.id
    assert paid.source_type == "payment"
    assert paid.reference == payment.payment_number
    assert paid.detail == "Mobile money QWE123"
    assert paid.invoice_number == invoice.invoice_number
    # The current frontend shows these as they are.
    assert charge.description == f"Invoice {invoice.invoice_number}"
    assert paid.description.startswith("Payment Received — KES 10.00 for ")


def test_matches_the_prototype_reference_statement(db):
    """The figures of ``prototype/Statement SOA-0001.html``."""
    customer = make_customer(db)
    old = past_invoice(
        db, customer, "INV-0001", date(2025, 11, 1), date(2025, 12, 1), "506688"
    )
    past_payment(db, old, "PMT-0001", date(2025, 12, 8), "506688")
    part_paid = past_invoice(
        db, customer, "INV-0005", date(2026, 6, 1), date(2026, 7, 1), "156600"
    )
    past_payment(db, part_paid, "PMT-0005", date(2026, 7, 5), "100000")
    past_invoice(
        db, customer, "INV-0007", date(2026, 9, 15), date(2026, 10, 15), "113100"
    )
    past_invoice(
        db, customer, "INV-0010", date(2026, 11, 20), date(2026, 12, 20), "156600"
    )

    result = CustomerService(db).generate_statement(
        customer.id, date(2025, 12, 2), date(2026, 12, 2)
    )

    digits = customer.customer_code.removeprefix("CUS-")
    assert result.statement_number == f"SOA-{digits}-20261202"
    assert result.summary.opening_balance == Decimal("506688.00")
    assert result.summary.invoiced_amount == Decimal("426300.00")
    assert result.summary.amount_paid == Decimal("606688.00")
    assert result.summary.balance_due == Decimal("326300.00")
    assert [(row[0], row[3]) for row in rows(result)] == [
        ("PMT-0001", ZERO),
        ("INV-0005", Decimal("156600.00")),
        ("PMT-0005", Decimal("56600.00")),
        ("INV-0007", Decimal("169700.00")),
        ("INV-0010", Decimal("326300.00")),
    ]
    assert [(i.invoice_number, i.balance) for i in result.outstanding_invoices] == [
        ("INV-0005", Decimal("56600.00")),
        ("INV-0007", Decimal("113100.00")),
        ("INV-0010", Decimal("156600.00")),
    ]
    assert result.overdue_amount == Decimal("169700.00")
    assert result.ageing.current == Decimal("156600.00")
    assert result.ageing.days_31_60 == Decimal("113100.00")
    assert result.ageing.over_90 == Decimal("56600.00")
    assert result.reconciled


def test_the_whole_history_starts_at_the_first_entry(db):
    customer = make_customer(db)
    service = CustomerService(db)
    unused = service.generate_statement(customer.id, preset=StatementRange.ALL)
    assert unused.period_start == reporting_date()

    make_invoice(db, customer, dated=-900)  # a draft is no entry
    make_invoice(db, customer, sent=True, dated=-800)
    result = service.generate_statement(customer.id, preset=StatementRange.ALL)
    assert (result.period_start, result.period_end) == (day(-800), reporting_date())
    assert result.summary.opening_balance == ZERO


def test_another_organisation_sees_nothing(db):
    customer = make_customer(db)
    make_invoice(db, customer, sent=True)
    db.commit()
    other = create_organisation(db, "Other Ltd", "other")
    with (
        tenancy.organisation_scope(other.id, db),
        pytest.raises(NotFoundException),
    ):
        statement(db, customer)


# PDF and Excel

MARKUP = "<b>Tom & Sons</i> <img src='x'/>"
PAYMENT_DETAILS = {
    "bank": {
        "bank_name": "Stanbic & Co <x>",
        "branch": "Galleria",
        "account_name": "First Ltd",
        "account_number": "0100008015842",
        "currency": "KES",
    }
}


@pytest.fixture
def account(db):
    """A customer with markup everywhere, a part-paid, an overpaid and an
    unpaid invoice; balance due 520, of which 60 is overdue."""
    owner = db.get(OwnerProfile, FIRST_ORGANISATION_ID)
    owner.address = MARKUP
    customer = make_customer(db, MARKUP, address=MARKUP, city="Nairobi")
    evil = [{**line(), "item_name": f"{MARKUP} long name" * 4}]
    part_paid = make_invoice(
        db, customer, sent=True, dated=-40, due=-10, lines=[line("100.00")]
    )
    pay(db, part_paid, "40.00", dated=-20)
    overpaid = make_invoice(db, customer, sent=True, dated=-30, due=-5, lines=evil)
    pay(db, overpaid, "140.00", dated=-20, reference="=HYPERLINK(1)")
    make_invoice(db, customer, sent=True, dated=-5, lines=[line("500.00")])
    db.commit()
    return customer


def render(db, customer, monkeypatch=None, details=None) -> str:
    if details:
        original = OwnerService.owner_info
        monkeypatch.setattr(
            OwnerService,
            "owner_info",
            lambda self, source: original(self, source).model_copy(
                update={"payment_details": details}
            ),
        )
    content, _ = CustomerService(db).generate_statement_pdf(
        customer.id, day(-60), day(0)
    )
    return pdf_text(content)


def test_pdf_shows_the_whole_layout_with_user_text_as_text(db, account, monkeypatch):
    text = render(db, account, monkeypatch, PAYMENT_DETAILS)

    for expected in (
        "Statement of Account",
        "STATEMENT FOR",
        "FROM",
        "STATEMENT DETAILS",
        f"SOA-{account.customer_code.removeprefix('CUS-')}-{reporting_date():%Y%m%d}",
        "OPENING BALANCE",
        "3 invoices",
        "2 payments",
        "KES 520.00",
        "Account activity",
        "Totals for the period",
        "Outstanding invoices",
        "Overdue",
        "of 100.00",
        "Not yet due",
        "Less customer credit",
        "-40.00",
        "of which KES 60.00 is overdue",
        "Bank: Stanbic & Co <x>, Galleria",
        "<b>Tom & Sons</i>",
    ):
        assert expected in text, expected


def test_pdf_of_an_account_in_credit(db):
    customer = make_customer(db)
    pay(db, make_invoice(db, customer, sent=True), "150.00")
    text = render(db, customer)
    assert "KES -50.00" in text
    assert "in credit, nothing to pay" in text
    assert "Outstanding invoices" not in text


def test_pdf_of_an_empty_period_and_of_a_long_one(db):
    customer = make_customer(db)
    assert "No transactions in this period" in render(db, customer)
    for number in range(80):
        past_invoice(db, customer, f"INV-L{number:03}", day(-9), day(9), "999999999.99")
    content, _ = CustomerService(db).generate_statement_pdf(customer.id)
    assert len(PdfReader(io.BytesIO(content)).pages) > 3
    assert "INV-L079" in pdf_text(content)


def sheet_rows(content: bytes) -> list[list]:
    sheet = load_workbook(io.BytesIO(content)).active
    return [
        [cell.value for cell in row if cell.value is not None] for row in sheet.rows
    ]


def test_excel_has_the_spec_columns_unpaid_invoices_and_ageing(db, account):
    content, result = CustomerService(db).generate_statement_excel(
        account.id, day(-60), day(0)
    )
    sheet = sheet_rows(content)

    assert ["Statement no.", result.statement_number] in sheet
    assert ["Customer", MARKUP] in sheet
    assert ["Date", "Reference", "Description", "Debit", "Credit", "Balance"] in sheet
    heading = next(i for i, row in enumerate(sheet) if row[:1] == ["Invoice"])
    assert sheet[heading] == [
        "Invoice",
        "Date",
        "Due",
        "Amount",
        "Paid",
        "Balance",
        "Days overdue",
    ]
    assert [row[3:] for row in sheet[heading + 1 : heading + 3]] == [
        [100, 40, 60, 10],
        [500, 0, 500, 0],
    ]
    assert sheet[heading + 3] == ["Less customer credit", -40]
    ageing = next(i for i, row in enumerate(sheet) if row[:1] == ["Ageing"])
    assert sheet[ageing][1:] == [
        "Current",
        "1-30 days",
        "31-60 days",
        "61-90 days",
        "Over 90 days",
        "Credit",
        "Total due",
    ]
    assert sheet[ageing + 1] == [500, 60, 0, 0, 0, -40, 520]
    payments = [row for row in sheet if str(row[1:2]).startswith("['PMT-")]
    assert "=HYPERLINK(1)" in payments[1][2]
    assert payments[1][2].startswith("Payment · Bank transfer ")


def test_excel_never_holds_a_formula_from_user_text(db):
    owner = db.get(OwnerProfile, FIRST_ORGANISATION_ID)
    owner.full_name = "+SUM(1)"
    customer = make_customer(db, "=cmd|'/c calc'!A0")
    make_invoice(db, customer, sent=True, lines=[{**line(), "item_name": "@SUM(1)"}])

    content, _ = CustomerService(db).generate_statement_excel(customer.id)

    cells = [c for row in load_workbook(io.BytesIO(content)).active.rows for c in row]
    assert not [c.value for c in cells if c.data_type == "f"]
    values = {c.value for c in cells}
    assert {"'=cmd|'/c calc'!A0", "'+SUM(1)"} <= values


# HTTP


@pytest.fixture
def headers(db):
    user = User(
        email="statement@example.com",
        first_name="Ada",
        last_name="Obi",
        password_hash="hash",
        is_active=True,
        role="manager",
    )
    db.add(user)
    db.commit()
    return auth_headers(user)


def test_endpoints_share_the_period_and_name_the_files(db, client, headers, account):
    url = f"/api/v1/customers/{account.id}/statement"
    params = {"range": "this_year"}

    body = client.get(url, headers=headers, params=params).json()
    assert body["period_start"] == f"{reporting_date().year}-01-01"
    assert body["customer_name"] == MARKUP
    assert body["reconciled"] is True

    pdf = client.get(f"{url}/pdf", headers=headers, params=params)
    assert pdf.content.startswith(b"%PDF")
    assert f'"{body["statement_number"]}.pdf"' in pdf.headers["content-disposition"]

    excel = client.get(f"{url}/excel", headers=headers, params=params)
    assert excel.status_code == 200
    assert (
        f'"Statement_{account.customer_code}_{body["period_start"]}_to_'
        f'{body["period_end"]}.xlsx"' in excel.headers["content-disposition"]
    )

    for path in ("", "/pdf", "/excel"):
        bad = client.get(
            f"{url}{path}",
            headers=headers,
            params={"period_start": "2026-02-01", "period_end": "2026-01-01"},
        )
        assert bad.status_code == 400


def test_the_endpoints_hide_another_organisations_customer(db, client, headers):
    other = create_organisation(db, "Other Ltd", "other")
    with tenancy.organisation_scope(other.id, db):
        theirs = make_customer(db).id
        db.commit()
    for path in ("", "/pdf", "/excel"):
        response = client.get(
            f"/api/v1/customers/{theirs}/statement{path}", headers=headers
        )
        assert response.status_code == 404
