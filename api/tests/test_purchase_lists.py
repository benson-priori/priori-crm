"""Totals, filters and vendor payments of the purchases lists.

Also the vendors from before a vendor had one currency: each currency they
have expenses in stays an account of its own.
"""

import io
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.common import tenancy
from app.common.email_outbox import EmailOutbox
from app.common.pagination import PaginationParams
from app.constants.enums import ExpenseStatus, PaymentMethod, TaxType, UserRole
from app.modules.auth.models import User
from app.modules.expenses.schemas import (
    ExpenseFilterParams,
    VendorPaymentFilterParams,
)
from app.modules.purchase_orders.schemas import PurchaseOrderFilterParams
from app.modules.vendors.schemas import VendorFilterParams
from app.modules.vendors.service import VendorService
from tests.conftest import auth_headers, create_organisation
from tests.purchase_helpers import (
    bill,
    expenses,
    make_expense,
    make_order,
    make_vendor,
    orders,
    pay_vendor,
    receive,
)
from tests.sales_helpers import day, line

PAGE = PaginationParams(page=1, per_page=50, with_total=True)


def headers(db, role: UserRole) -> dict[str, str]:
    user = User(
        email=f"{role.value}@lists.test",
        password_hash="x",
        first_name="Ada",
        last_name="Obi",
        role=role.value,
    )
    db.add(user)
    db.commit()
    return auth_headers(user)


@pytest.fixture
def older_vendor(db):
    """Billed in dollars now, with shillings still owed from before."""
    vendor = make_vendor(db, "Older Ltd", email="older@vendor.example.com")
    shillings = make_expense(db, vendor, dated=-50, due=-20, lines=[line("900.00")])
    pay_vendor(db, shillings, "400.00", dated=-30)
    vendor.currency = "USD"
    db.flush()
    make_expense(db, vendor, dated=-5, due=25, lines=[line("70.00")])
    return vendor


# Vendors


def test_the_city_is_kept(db):
    assert make_vendor(db, city="Nairobi").city == "Nairobi"


def test_each_currency_is_owed_on_its_own(db, older_vendor):
    vendor = VendorService(db).get_by_id(older_vendor.id)
    assert [(b.currency, b.unpaid, b.overdue) for b in vendor.balances] == [
        ("USD", D("70.00"), D("0.00")),
        ("KES", D("500.00"), D("500.00")),
    ]
    assert (vendor.payables, vendor.overdue_total) == (D("70.00"), D("0.00"))
    assert vendor.statement_currencies == ["USD", "KES"]


def test_the_list_finds_who_is_owed_and_who_is_overdue(db, older_vendor):
    service = VendorService(db)
    settled, owed = make_vendor(db), make_vendor(db)
    paid = make_expense(db, settled)
    pay_vendor(db, paid, "150.00")
    make_expense(db, owed)

    def listed(status):
        page = service.list_vendors(PAGE, VendorFilterParams(status=status))
        assert page.metadata.total == len(page.items)
        return {row.id for row in page.items}

    assert listed("owing") == {older_vendor.id, owed.id}
    assert listed("overdue") == {older_vendor.id}
    counts = service.get_status_counts()
    assert (counts.all, counts.owing, counts.overdue) == (3, 2, 1)


# The statement in another currency


def test_a_statement_is_in_the_vendors_own_currency_unless_asked(db, older_vendor):
    service = VendorService(db)
    own = service.generate_statement(older_vendor.id)
    assert (own.currency, own.summary.balance_due) == ("USD", D("70.00"))
    assert own.statement_number.endswith(f"-{day(0):%Y%m%d}")
    same = service.generate_statement(older_vendor.id, currency="USD")
    assert same.statement_number == own.statement_number

    other = service.generate_statement(older_vendor.id, currency="KES")
    assert (other.currency, other.summary.balance_due) == ("KES", D("500.00"))
    assert other.statement_number == f"{own.statement_number}-KES"
    assert [row.expense_reference for row in other.outstanding_expenses] == ["EXP-0001"]
    assert other.reconciled


def test_the_files_and_the_email_hold_the_currency_asked_for(db, client, older_vendor):
    manager = headers(db, UserRole.MANAGER)
    url = f"/api/v1/vendors/{older_vendor.id}/statement"
    params = {"currency": "KES"}
    number = client.get(url, headers=manager, params=params).json()["statement_number"]

    pdf = client.get(f"{url}/pdf", headers=manager, params=params)
    assert f'"{number}.pdf"' in pdf.headers["content-disposition"]
    text = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
    assert "KES" in text
    assert "500.00" in text
    assert "70.00" not in text

    excel = client.get(f"{url}/excel", headers=manager, params=params)
    assert "_KES_" in excel.headers["content-disposition"]
    sheet = load_workbook(io.BytesIO(excel.content)).active
    cells = {row[0]: row[1] for row in sheet.iter_rows(values_only=True)}
    assert (cells["Currency"], cells["Balance owed"]) == ("KES", 500)

    draft = client.get(f"{url}/email-draft", headers=manager, params=params).json()
    assert draft["attachment_name"] == f"{number}.pdf"
    assert "KES" in draft["body"]
    assert client.post(f"{url}/send", headers=manager, params=params).is_success
    assert db.query(EmailOutbox).one().statement_currency == "KES"


def test_an_email_in_the_own_currency_is_the_same_document(db, client, older_vendor):
    manager = headers(db, UserRole.MANAGER)
    url = f"/api/v1/vendors/{older_vendor.id}/statement/send"
    assert client.post(url, headers=manager, params={"currency": "USD"}).is_success
    assert db.query(EmailOutbox).one().statement_currency is None


# Expenses


def test_what_is_owed_and_spent_per_currency(db, older_vendor):
    service = expenses(db)
    overpaid = make_expense(db, make_vendor(db), dated=-40, lines=[line("100.00")])
    pay_vendor(db, overpaid, "130.00")
    gone = make_expense(db, make_vendor(db))
    service.cancel(gone.id)

    kes, usd = service.get_totals()
    assert (kes.currency, kes.outstanding, kes.outstanding_count) == (
        "KES",
        D("500.00"),
        1,
    )
    assert (kes.overdue, kes.overdue_count, kes.credit) == (D("500.00"), 1, D("30.00"))
    assert (usd.currency, usd.outstanding, usd.overdue) == (
        "USD",
        D("70.00"),
        D("0.00"),
    )
    kes, usd = service.get_spending()
    assert (kes.total, kes.paid, kes.count) == (D("1000.00"), D("530.00"), 2)
    assert (usd.total, usd.paid, usd.count) == (D("70.00"), D("0.00"), 1)
    taxed = make_expense(
        db, make_vendor(db), lines=[line("50.00", tax_type=TaxType.VAT_16)]
    )
    (row,) = service.get_spending(ExpenseFilterParams(vendor_id=taxed.vendor_id))
    assert (row.total, row.net) == (D("58.00"), D("50.00"))


def test_the_totals_and_counts_follow_the_lists_filters(db, older_vendor):
    service = expenses(db)
    make_expense(db, make_vendor(db), dated=-1)
    mine = ExpenseFilterParams(vendor_id=older_vendor.id, search="older")
    assert service.get_status_counts(mine).all == 2
    assert [row.currency for row in service.get_totals(mine)] == ["KES", "USD"]
    recent = mine.model_copy(update={"date_from": day(-10)})
    assert [row.currency for row in service.get_spending(recent)] == ["USD"]
    # The tabs keep their counts when one of them is open.
    late = mine.model_copy(update={"statuses": [ExpenseStatus.OVERDUE]})
    assert service.get_status_counts(late).all == 2
    assert [row.count for row in service.get_spending(late)] == [1]
    # On an earlier day the first expense was not due yet.
    then = mine.model_copy(update={"as_of": day(-25)})
    assert service.get_totals(then)[0].overdue == D("0.00")


# Vendor payments


def test_payments_are_listed_with_what_they_settled(db, older_vendor):
    other = make_expense(db, make_vendor(db, "Other Supplies"), dated=-10)
    pay_vendor(
        db,
        other,
        "20.00",
        dated=-2,
        payment_method=PaymentMethod.CASH,
        reference=None,
    )
    service = expenses(db)
    page = service.list_payments(PAGE, VendorPaymentFilterParams())
    assert [(p.payment_number, p.vendor_name, p.currency) for p in page.items] == [
        ("VP-0002", "Other Supplies", "KES"),
        ("VP-0001", "Older Ltd", "KES"),
    ]
    assert page.items[1].expense_reference == "EXP-0001"

    def found(**filters) -> list[str]:
        given = VendorPaymentFilterParams(**filters)
        rows = service.list_payments(PAGE, given).items
        assert sum(t.count for t in service.payment_totals(given)) == len(rows)
        return [row.payment_number for row in rows]

    assert found(vendor_id=older_vendor.id) == ["VP-0001"]
    assert found(method="cash") == ["VP-0002"]
    assert found(date_to=day(-20)) == ["VP-0001"]
    assert found(search="EXP-0001") == ["VP-0001"]
    assert found(currency="USD") == []
    [total] = service.payment_totals(VendorPaymentFilterParams())
    assert (total.currency, total.amount) == ("KES", D("420.00"))


def test_only_managers_see_what_was_spent(db, client, older_vendor):
    db.commit()
    member, manager = headers(db, UserRole.MEMBER), headers(db, UserRole.MANAGER)
    for path, allowed in (
        ("expenses/totals", True),
        ("expenses/payments", True),
        ("expenses/spending", False),
        ("expenses/payments/totals", False),
    ):
        assert client.get(f"/api/v1/{path}", headers=manager).status_code == 200
        answer = client.get(f"/api/v1/{path}", headers=member).status_code
        assert answer == (200 if allowed else 403)


def test_another_organisation_sees_none_of_it(db, older_vendor):
    db.commit()
    other = create_organisation(db, "Other Ltd", "other")
    with tenancy.organisation_scope(other.id, db):
        assert expenses(db).get_totals() == []
        assert expenses(db).get_spending() == []
        assert expenses(db).list_payments(PAGE, VendorPaymentFilterParams()).items == []
        assert orders(db).get_totals() == []
        assert VendorService(db).get_status_counts().owing == 0


# Purchase orders


def test_orders_total_per_currency_and_say_what_is_left_to_bill(db):
    vendor, dollars = make_vendor(db), make_vendor(db, currency="USD")
    units = [line("10.00", quantity="10")]
    make_order(db, vendor, "draft", lines=units)
    make_order(db, vendor, "canceled", lines=units)
    make_order(db, dollars, "pending", lines=units)
    part = make_order(db, vendor, "sent", lines=units)
    receive(db, part, 4)
    bill(db, part)

    service = orders(db)
    kes, usd = service.get_totals()
    assert (kes.currency, kes.total, kes.count) == ("KES", D("200.00"), 2)
    assert (kes.pending, kes.pending_count) == (D("0.00"), 0)
    assert (kes.unbilled, kes.unbilled_count) == (D("60.00"), 1)
    assert (usd.pending, usd.pending_count, usd.unbilled) == (
        D("100.00"),
        1,
        D("0.00"),
    )
    only = PurchaseOrderFilterParams(vendor_id=dollars.id)
    assert [row.currency for row in service.get_totals(only)] == ["USD"]
    assert service.get_status_counts(only).all == 1


def test_the_list_says_the_same_about_billing_as_the_order(db):
    vendor = make_vendor(db)
    for status in ("draft", "pending", "approved", "sent", "partial", "received"):
        make_order(db, vendor, status)
    billed = make_order(db, vendor, "approved")
    bill(db, billed)
    for status in ("partial", "received"):
        bill(db, make_order(db, vendor, status))
    service = orders(db)
    rows = service.list_purchase_orders(PAGE).items
    assert {row.can_bill for row in rows} == {True, False}
    for row in rows:
        assert row.can_bill == service.get_by_id(row.id).can_bill
