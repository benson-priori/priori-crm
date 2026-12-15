"""Vendor statement of account (handoff §5.2 and §6): data, PDF and Excel.

The shared ledger, periods and layout are covered by the customer statement
tests; these cover what a vendor statement puts into them.
"""

import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.common import tenancy
from app.common.exceptions import NotFoundException
from app.common.reporting_time import reporting_date
from app.common.statement import StatementRange
from app.modules.auth.models import User
from app.modules.owner.service import OwnerService
from app.modules.vendors.service import VendorService
from tests.conftest import auth_headers, create_organisation
from tests.purchase_helpers import (
    bill,
    expenses,
    make_expense,
    make_order,
    make_vendor,
    pay_vendor,
)
from tests.sales_helpers import day, line

MARKUP = "Nut & Bolt <b>Ltd"


@pytest.fixture
def account(db):
    """A vendor with an old paid bill, an overdue one and a part-paid one."""
    vendor = make_vendor(db, MARKUP, payment_terms_days=14)
    old = make_expense(db, vendor, dated=-90, due=-60, lines=[line("500.00")])
    pay_vendor(db, old, "200.00", dated=-80)
    pay_vendor(db, old, "300.00", dated=-20, reference="TRX-2")
    make_expense(
        db,
        vendor,
        dated=-40,
        due=-10,
        lines=[line("250.00")],
        vendor_reference="INV-9",
        description="Hosting",
    )
    part = make_expense(db, vendor, dated=-5, due=25, lines=[line("100.00")])
    pay_vendor(db, part, "60.00", dated=-1, reference="TRX-3")
    return vendor


def statement(db, vendor, start: int = -365, end: int = 0):
    return VendorService(db).generate_statement(vendor.id, day(start), day(end))


def rows(result) -> list[tuple]:
    return [
        (t.reference, t.amount, t.payment, t.balance) for t in result.transactions[1:]
    ]


def money(*values) -> tuple:
    return tuple(Decimal(value) for value in values)


def test_bills_and_payments_run_to_the_balance_owed(db, account):
    result = statement(db, account)
    assert rows(result) == [
        ("EXP-0001", *money("500.00", "0.00", "500.00")),
        ("VP-0001", *money("0.00", "200.00", "300.00")),
        ("EXP-0002", *money("250.00", "0.00", "550.00")),
        ("VP-0002", *money("0.00", "300.00", "250.00")),
        ("EXP-0003", *money("100.00", "0.00", "350.00")),
        ("VP-0003", *money("0.00", "60.00", "290.00")),
    ]
    assert [
        (e.expense_reference, e.balance, e.days_overdue)
        for e in result.outstanding_expenses
    ] == [
        ("EXP-0002", Decimal("250.00"), 10),
        ("EXP-0003", Decimal("40.00"), 0),
    ]
    assert result.outstanding_expenses[0].vendor_reference == "INV-9"
    assert (result.ageing.current, result.ageing.days_1_30) == money("40", "250")
    assert result.overdue_amount == Decimal("250.00")
    assert result.reconciled
    end = reporting_date()
    assert result.statement_number == f"VST-0001-{end:%Y%m%d}"


def test_a_later_start_folds_earlier_activity_into_the_opening(db, account):
    result = statement(db, account, start=-30)
    assert result.summary.opening_balance == Decimal("550.00")
    assert [row[0] for row in rows(result)] == ["VP-0002", "EXP-0003", "VP-0003"]
    assert result.summary.balance_due == Decimal("290.00")


def test_a_past_end_ignores_what_came_later(db, account):
    result = statement(db, account, end=-30)
    assert result.summary.balance_due == Decimal("550.00")
    assert [
        (e.expense_reference, e.paid, e.balance) for e in result.outstanding_expenses
    ] == [
        ("EXP-0001", *money("200.00", "300.00")),
        ("EXP-0002", *money("0.00", "250.00")),
    ]
    assert result.reconciled


def test_overpayment_is_one_credit_line_not_a_bill(db):
    vendor = make_vendor(db)
    over = make_expense(db, vendor, dated=-10)
    pay_vendor(db, over, "130.00", dated=-9)
    make_expense(db, vendor, dated=-5, lines=[line("50.00")])
    result = statement(db, vendor)
    assert [e.expense_reference for e in result.outstanding_expenses] == ["EXP-0002"]
    assert (result.outstanding_total, result.vendor_credit) == money("50", "30")
    assert result.summary.balance_due == Decimal("20.00")
    assert result.reconciled


def test_orders_cancelled_expenses_and_others_stay_off_it(db):
    vendor = make_vendor(db)
    order = make_order(db, vendor, "sent", dated=-3)
    expenses(db).cancel(make_expense(db, vendor).id)
    make_expense(db, make_vendor(db))
    assert rows(statement(db, vendor)) == []

    billed = bill(db, order)
    assert [row[0] for row in rows(statement(db, vendor))] == [billed.expense_reference]


def test_all_activity_starts_at_the_first_bill(db, account):
    result = VendorService(db).generate_statement(account.id, preset=StatementRange.ALL)
    assert (result.period_start, result.period_end) == (day(-90), day(0))


def test_the_pdf_shows_the_account_and_typed_text_as_typed(db, account):
    owner = OwnerService(db).current_profile()
    owner.payment_details = {"mpesa": {"paybill": "400200", "account": "A1"}}
    owner.email = "accounts@example.com"
    db.flush()
    content, result = VendorService(db).generate_statement_pdf(account.id)
    pages = PdfReader(io.BytesIO(content)).pages
    text = " ".join(" ".join(page.extract_text() for page in pages).split())
    for expected in (
        "VENDOR STATEMENT",
        result.statement_number,
        MARKUP,
        "VP-0002",
        "EXP-0002",
        "290.00",
        "accounts@example.com",
    ):
        assert expected.lower() in text.lower(), expected
    # It is us who owe: our own pay-in details have no place here.
    assert "400200" not in text


def test_the_workbook_has_the_agreed_layout(db, account):
    content, result = VendorService(db).generate_statement_excel(account.id)
    sheet = list(load_workbook(io.BytesIO(content)).active.iter_rows(values_only=True))
    facts = {row[0]: row[1] for row in sheet[:14] if row[0]}
    assert facts["Vendor"] == MARKUP
    assert facts["Statement no."] == result.statement_number
    assert (facts["Billed"], facts["Paid"], facts["Balance owed"]) == (850, 560, 290)
    header = sheet.index(
        ("Date", "Reference", "Description", "Billed", "Paid", "Balance", None)
    )
    assert sheet[header + 1][2:] == ("Opening balance", None, None, 0, None)
    assert sheet[header + 4][1:] == (
        "EXP-0002",
        "Bill · Hosting · INV-9",
        250,
        None,
        550,
        None,
    )
    assert sheet[header + 8][2:] == ("Closing balance", 850, 560, 290, None)
    unpaid = sheet.index(
        ("Expense", "Vendor ref.", "Date", "Due", "Amount", "Paid", "Balance")
    )
    assert [(r[0], r[1], r[6]) for r in sheet[unpaid + 1 :]] == [
        ("EXP-0002", "INV-9", 250),
        ("EXP-0003", None, 40),
    ]


@pytest.fixture
def headers(db):
    user = User(
        email="statement@example.com",
        first_name="Ada",
        last_name="Obi",
        password_hash="hash",
        is_active=True,
        role="member",
    )
    db.add(user)
    db.commit()
    return auth_headers(user)


def test_the_endpoints_share_the_period_and_name_the_files(
    db, client, headers, account
):
    url = f"/api/v1/vendors/{account.id}/statement"
    params = {"range": "this_year"}
    body = client.get(url, headers=headers, params=params).json()
    assert body["period_start"] == f"{reporting_date().year}-01-01"

    pdf = client.get(f"{url}/pdf", headers=headers, params=params)
    assert pdf.content.startswith(b"%PDF")
    assert f'"{body["statement_number"]}.pdf"' in pdf.headers["content-disposition"]
    excel = client.get(f"{url}/excel", headers=headers, params=params)
    assert (
        f'"VendorStatement_VEN-0001_{body["period_start"]}_to_'
        f'{body["period_end"]}.xlsx"' in excel.headers["content-disposition"]
    )
    for path in ("", "/pdf", "/excel"):
        bad = client.get(
            f"{url}{path}",
            headers=headers,
            params={"period_start": "2026-02-01", "period_end": "2026-01-01"},
        )
        assert bad.status_code == 400


def test_another_organisations_vendor_is_not_found(db, client, headers):
    other = create_organisation(db, "Other Ltd", "other")
    with tenancy.organisation_scope(other.id, db):
        theirs = make_vendor(db).id
        db.commit()
    for path in ("", "/pdf", "/excel"):
        response = client.get(
            f"/api/v1/vendors/{theirs}/statement{path}", headers=headers
        )
        assert response.status_code == 404
    with pytest.raises(NotFoundException):
        statement(db, type("Gone", (), {"id": theirs}))
