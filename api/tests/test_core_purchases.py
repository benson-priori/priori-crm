"""Purchases against the approved spec (handoff §4): vendors, orders, expenses."""

import io
import threading
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import func

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.excel import ExcelExporter
from app.common.exceptions import (
    AppException,
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.common.pagination import PaginationParams
from app.constants.enums import (
    Currency,
    PaymentMethod,
    PurchaseCategory,
    PurchaseOrderStatus,
    TaxType,
    UserRole,
)
from app.modules.auth.models import User
from app.modules.expenses.models import Expense, ExpensePayment
from app.modules.expenses.schemas import (
    ExpenseFilterParams,
    ExpensePaymentCreate,
    ExpenseUpdate,
)
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.purchase_orders.schemas import (
    PurchaseOrderBill,
    PurchaseOrderFilterParams,
    PurchaseOrderReceive,
    PurchaseOrderUpdate,
)
from app.modules.reports.service import ReportsService
from app.modules.statements.schemas import RangePreset, ReportPeriod
from app.modules.vendors.models import Vendor
from app.modules.vendors.schemas import VendorFilterParams, VendorUpdate
from app.modules.vendors.service import VendorService
from tests.conftest import (
    USING_POSTGRES,
    TestingSessionLocal,
    auth_headers,
    create_organisation,
)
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

PAGE = PaginationParams(page=1, per_page=20)
TEN_UNITS = [line("100.00", "10")]
STATES = (
    "draft",
    "pending",
    "approved",
    "sent",
    "partial",
    "received",
    "canceled",
)

postgres_only = pytest.mark.skipif(not USING_POSTGRES, reason="PostgreSQL only")


@pytest.fixture
def vendor(db) -> Vendor:
    return make_vendor(db)


def _report_period() -> ReportPeriod:
    return ReportPeriod.resolve(RangePreset.CUSTOM, day(-1), day(0))


def audit_actions(db, record) -> list[str]:
    rows = (
        db.query(AuditEvent.action)
        .filter(AuditEvent.entity_id == record.id)
        .order_by(AuditEvent.created_at)
    )
    return [row.action for row in rows]


# Vendors


def test_a_vendor_has_a_code_a_category_and_terms(db):
    vendor = make_vendor(db, category=PurchaseCategory.HARDWARE, payment_terms_days=14)
    assert vendor.vendor_code == "VEN-0001"
    assert make_vendor(db).category == PurchaseCategory.OTHER

    expense = expenses(db).create(
        _expense_data(vendor, expense_date=day(-3), due_date=None)
    )
    assert expense.category == PurchaseCategory.HARDWARE
    assert expense.due_date == day(11)

    found = VendorService(db).list_vendors(
        PAGE, VendorFilterParams(category=PurchaseCategory.HARDWARE)
    )
    assert [v.id for v in found.items] == [vendor.id]


def _expense_data(vendor, **values):
    from app.modules.expenses.schemas import ExpenseCreate

    return ExpenseCreate(vendor_id=vendor.id, line_items=[line()], **values)


@pytest.mark.parametrize("make", [make_order, make_expense])
def test_the_currency_locks_after_the_first_order_or_expense(db, make):
    service = VendorService(db)
    vendor = make_vendor(db)
    service.update(vendor.id, VendorUpdate(currency="USD"), vendor.version)
    assert vendor.currency == "USD"

    document = make(db, vendor)
    assert document.currency == "USD"
    with pytest.raises(BadRequestException, match="currency is locked"):
        service.update(vendor.id, VendorUpdate(currency="KES"), vendor.version)
    # The same currency, and other changes, still go through.
    service.update(
        vendor.id, VendorUpdate(currency="USD", city="Kisumu"), vendor.version
    )


def test_vendor_names_are_unique_whatever_their_case(db, vendor):
    service = VendorService(db)
    with pytest.raises(ConflictException):
        make_vendor(db, f"  {vendor.vendor_name.upper()} ")
    other = make_vendor(db)
    with pytest.raises(ConflictException):
        service.update(
            other.id, VendorUpdate(vendor_name=vendor.vendor_name), other.version
        )


def test_a_kenyan_vendor_needs_a_valid_kra_pin(db, vendor):
    with pytest.raises(AppException, match="PIN"):
        make_vendor(db, country="KE", tax_id_pin="nonsense")
    with pytest.raises(AppException, match="PIN"):
        VendorService(db).update(
            vendor.id, VendorUpdate(country="KE", tax_id_pin="bad"), vendor.version
        )
    assert make_vendor(db, country="UG", tax_id_pin="1000123").tax_id_pin == "1000123"


@pytest.mark.parametrize("make", [make_order, make_expense])
def test_a_vendor_with_documents_is_deactivated_not_deleted(db, make):
    service = VendorService(db)
    unused = make_vendor(db)
    service.delete(unused.id)
    assert db.get(Vendor, unused.id) is None

    used = make_vendor(db)
    make(db, used)
    with pytest.raises(BadRequestException, match="Deactivate"):
        service.delete(used.id)


def test_an_inactive_vendor_takes_payments_but_nothing_new(db, vendor):
    owed = make_expense(db, vendor)
    order = make_order(db, vendor, "sent")
    VendorService(db).deactivate(vendor.id)
    for attempt in (
        lambda: make_order(db, vendor),
        lambda: make_expense(db, vendor),
        lambda: bill(db, order),
    ):
        with pytest.raises(BadRequestException):
            attempt()
    pay_vendor(db, owed, "100.00")
    assert owed.status == "paid"


# Purchase orders: the workflow


def test_an_order_goes_from_draft_to_received(db, vendor):
    order = make_order(db, vendor, lines=TEN_UNITS)
    service = orders(db)
    assert order.status == "draft"
    service.submit(order.id)
    assert (order.status, order.submitted_at is not None) == ("pending", True)
    service.approve(order.id, order.version)
    assert (order.status, order.approved_at is not None) == ("approved", True)
    service.mark_as_sent(order.id)
    assert order.status == "sent"
    receive(db, order, 4)
    assert (order.status, order.stored_status) == ("partial", "sent")
    receive(db, order, 6)
    assert (order.status, order.stored_status) == ("received", "sent")
    assert [len(r.lines) for r in order.receipts] == [1, 1]
    assert audit_actions(db, order) == [
        "submitted",
        "approved",
        "marked_sent",
        "received",
        "received",
    ]


def test_a_rejected_order_is_a_draft_again(db, vendor):
    order = make_order(db, vendor, "pending")
    orders(db).reject(order.id, order.version)
    assert (order.status, order.submitted_at) == ("draft", None)
    orders(db).submit(order.id)
    assert order.status == "pending"


ALLOWED = {
    "submit": {"draft"},
    "approve": {"pending"},
    "reject": {"pending"},
    # Marking a sent order as sent again does nothing.
    "send": {"approved", "sent", "partial", "received"},
    "receive": {"approved", "sent", "partial"},
    "bill": {"approved", "sent", "partial", "received"},
    "cancel": {"pending", "approved", "sent"},
    "delete": {"draft"},
    "edit": {"draft", "pending"},
}

ACTIONS = {
    "submit": lambda db, o: orders(db).submit(o.id),
    "approve": lambda db, o: orders(db).approve(o.id, o.version),
    "reject": lambda db, o: orders(db).reject(o.id),
    "send": lambda db, o: orders(db).mark_as_sent(o.id),
    "receive": lambda db, o: receive(db, o, 1),
    "bill": lambda db, o: bill(db, o),
    "cancel": lambda db, o: orders(db).cancel(o.id),
    "delete": lambda db, o: orders(db).delete(o.id),
    "edit": lambda db, o: orders(db).update(
        o.id, PurchaseOrderUpdate(notes="x"), o.version
    ),
}


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("action", ALLOWED)
def test_each_action_is_allowed_only_in_its_states(db, vendor, action, state):
    order = make_order(db, vendor, state, lines=TEN_UNITS)
    if state in ALLOWED[action]:
        ACTIONS[action](db, order)
    else:
        with pytest.raises(AppException) as refused:
            ACTIONS[action](db, order)
        assert refused.value.status_code in (400, 409)


@pytest.mark.parametrize("action", ["approve", "reject", "bill", "cancel"])
@pytest.mark.parametrize("role", [UserRole.MEMBER, None])
def test_deciding_and_billing_need_a_manager(db, vendor, action, role):
    order = make_order(db, vendor, "pending" if action != "bill" else "sent")
    service = orders(db, role)
    call = {
        "approve": lambda: service.approve(order.id, order.version),
        "reject": lambda: service.reject(order.id),
        "bill": lambda: service.bill(order.id, PurchaseOrderBill(), order.version),
        "cancel": lambda: service.cancel(order.id),
    }[action]
    with pytest.raises(ForbiddenException):
        call()


def test_an_order_edited_after_it_was_seen_is_not_approved(db, vendor):
    order = make_order(db, vendor, "pending")
    seen = order.version
    orders(db).update(
        order.id, PurchaseOrderUpdate(line_items=[line("9000.00")]), order.version
    )
    with pytest.raises(AppException) as refused:
        orders(db).approve(order.id, seen)
    assert refused.value.status_code == 409


def test_a_receipt_is_checked_against_dates_and_quantities(db, vendor):
    order = make_order(db, vendor, "sent", dated=-5, lines=TEN_UNITS)
    for quantity, dated in ((1, -6), (1, 1), (11, 0), (0, 0)):
        with pytest.raises(BadRequestException):
            receive(db, order, quantity, dated=dated)
    receive(db, order, 8, dated=-5)
    with pytest.raises(BadRequestException, match="Only 2"):
        receive(db, order, 3)

    other = make_order(db, vendor, "sent")
    with pytest.raises(NotFoundException):
        orders(db).receive(
            order.id,
            PurchaseOrderReceive(
                lines=[{"line_id": other.line_items[0].id, "quantity": 1}]
            ),
            order.version,
        )


def test_an_order_with_something_billed_or_received_is_not_cancelled(db, vendor):
    billed = make_order(db, vendor, "approved")
    bill(db, billed)
    received = make_order(db, vendor, "partial", lines=TEN_UNITS)
    for order in (billed, received):
        with pytest.raises(BadRequestException, match="received or billed"):
            orders(db).cancel(order.id)


def test_late_counts_from_the_delivery_date_until_received(db, vendor):
    order = make_order(db, vendor, "sent", dated=-10, deliver=-3)
    assert order.days_late == 3
    receive(db, order, 1)
    assert order.days_late == 0


def test_derived_order_statuses_filter_and_count(db, vendor):
    made = {
        state: make_order(db, vendor, state, lines=TEN_UNITS).id for state in STATES
    }
    service = orders(db)
    for state, order_id in made.items():
        rows = service.list_purchase_orders(
            PAGE, PurchaseOrderFilterParams(status=state)
        ).items
        assert [(row.id, row.status) for row in rows] == [(order_id, state)]
    counts = service.get_status_counts()
    assert counts.all == len(STATES)
    assert {getattr(counts, state) for state in STATES} == {1}


# Billing


def test_an_order_is_billed_for_what_was_received(db, vendor):
    order = make_order(
        db,
        vendor,
        "sent",
        lines=[line("100.00", "10"), line("50.00", "4")],
        discount_percentage=Decimal("10"),
        vat_enabled=True,
        vat_rate=Decimal("0.16"),
    )
    receive(db, order, 4)
    first = bill(db, order, vendor_reference="INV-77")
    assert [(i.quantity, i.po_line_id) for i in first.line_items] == [
        (Decimal("4.00"), order.line_items[0].id)
    ]
    # 400 less 10%, plus 16%.
    assert (first.subtotal, first.tax_total, first.total_due) == (
        Decimal("400.00"),
        Decimal("57.60"),
        Decimal("417.60"),
    )
    assert (first.purchase_order_id, first.po_reference) == (
        order.id,
        order.po_reference,
    )
    assert first.vendor_reference == "INV-77"
    with pytest.raises(BadRequestException, match="nothing left to bill"):
        bill(db, order)

    receive(db, order, 6, 4)
    second = bill(db, order)
    assert first.total_due + second.total_due == order.total == order.billed_total
    assert not order.can_bill


def test_before_anything_arrives_the_whole_order_is_billed(db, vendor):
    order = make_order(db, vendor, "approved", lines=TEN_UNITS)
    assert bill(db, order).total_due == order.total
    # Receiving later leaves nothing more to bill.
    receive(db, order, 10)
    assert not order.can_bill


def test_cancelling_the_expense_gives_the_quantities_back(db, vendor):
    order = make_order(db, vendor, "received", lines=TEN_UNITS)
    first = bill(db, order)
    expenses(db).cancel(first.id)
    db.refresh(order)
    assert first.status == "canceled"
    assert (order.can_bill, order.billed_total) == (True, Decimal("0.00"))
    again = bill(db, order)
    assert again.id != first.id
    assert order.billed_total == order.total


def test_an_expense_that_bills_an_order_keeps_its_vendor_and_lines(db, vendor):
    expense = bill(db, make_order(db, vendor, "sent"))
    service = expenses(db)
    for change in (
        {"vendor_id": make_vendor(db).id},
        {"line_items": [line("1.00")]},
    ):
        with pytest.raises(BadRequestException, match="bills purchase order"):
            service.update(expense.id, ExpenseUpdate(**change), expense.version)
    service.update(expense.id, ExpenseUpdate(vendor_reference="INV-9"), expense.version)
    assert expense.vendor_reference == "INV-9"


def test_an_order_is_a_commitment_never_a_payable(db, vendor):
    make_order(db, vendor, "sent", lines=TEN_UNITS)
    part = make_order(db, vendor, "sent", lines=TEN_UNITS)
    receive(db, part, 4)
    service = VendorService(db)
    assert service.get_payables_summary(vendor.id).total_unpaid == 0

    bill(db, part)
    assert service.get_payables_summary(vendor.id).total_unpaid == Decimal("400.00")
    card = service.get_purchase_orders_card(vendor.id, day(-1), day(0))
    assert (card.total, card.paid_total, card.pending_total) == (
        Decimal("2000.00"),
        Decimal("400.00"),
        Decimal("1600.00"),
    )

    # Reports: the billed part is spend, and only the rest is committed.
    reports = ReportsService(db)
    today = _report_period()
    metrics = reports.get_purchases_summary(today, Currency.KES).metrics
    assert (metrics.actual_spend, metrics.po_ordered, metrics.po_not_yet_billed) == (
        Decimal("400.00"),
        Decimal("2000.00"),
        Decimal("1600.00"),
    )
    assert metrics.outstanding_payables == Decimal("400.00")
    ledger = reports.list_purchases_ledger(today, Currency.KES, PAGE).items
    assert [row.amount for row in ledger] == [Decimal("400.00")]


# Expenses


def test_expense_totals_take_the_discount_before_vat(db, vendor):
    expense = make_expense(
        db,
        vendor,
        lines=[line("99.99", "3"), line("0.05")],
        discount_percentage=Decimal("12.5"),
        vat_enabled=True,
        vat_rate=Decimal("0.16"),
    )
    assert (expense.subtotal, expense.discount_value) == (
        Decimal("300.02"),
        Decimal("37.50"),
    )
    assert (expense.tax_total, expense.total_due) == (
        Decimal("42.00"),
        Decimal("304.52"),
    )
    reports, today = ReportsService(db), _report_period()
    by_type = reports.get_tax_report(today, Currency.KES).purchases_by_tax_type
    assert [(r.tax_type, r.taxable_value, r.tax_amount) for r in by_type] == [
        ("vat_16", Decimal("262.52"), Decimal("42.00"))
    ]
    spend = reports.get_purchases_summary(today, Currency.KES).vendors
    assert [row.actual_spend for row in spend] == [Decimal("262.52")]


def test_line_tax_follows_the_discount_in_the_tax_report(db, vendor):
    make_expense(
        db,
        vendor,
        lines=[line("100.00", "1", TaxType.VAT_16), line("100.00")],
        discount_percentage=Decimal("50"),
    )
    report = ReportsService(db).get_tax_report(_report_period(), Currency.KES)
    rows = report.purchases_by_tax_type
    assert {(r.tax_type, r.taxable_value, r.tax_amount) for r in rows} == {
        ("vat_16", Decimal("50.00"), Decimal("8.00")),
        ("no_tax", Decimal("50.00"), Decimal("0.00")),
    }


@pytest.mark.parametrize(
    ("due", "paid", "expected"),
    [
        (0, None, "pending"),
        (-1, None, "overdue"),
        (0, "40.00", "partial"),
        (-1, "40.00", "overdue"),
        (-1, "100.00", "paid"),
        (-1, "130.00", "paid"),
    ],
)
def test_expense_status_is_derived(db, vendor, due, paid, expected):
    expense = make_expense(db, vendor, dated=-20, due=due)
    if paid:
        pay_vendor(db, expense, paid)
    assert expense.status == expected
    assert expense.stored_status == "pending"
    shown = db.query(Expense.status).filter(Expense.id == expense.id).scalar()
    assert shown == expected


def test_status_and_balance_as_of_a_past_day(db, vendor):
    expense = make_expense(db, vendor, dated=-20, due=-5)
    pay_vendor(db, expense, "40.00", dated=-10)
    pay_vendor(db, expense, "60.00", dated=-2)
    service = expenses(db)
    for as_of, status, balance in (
        (-15, "pending", "100.00"),
        (-10, "partial", "60.00"),
        (-4, "overdue", "60.00"),
        (0, "paid", "0.00"),
    ):
        filters = ExpenseFilterParams(as_of=day(as_of))
        [row] = service.list_expenses(PAGE, filters).items
        assert (row.status, row.balance_due) == (status, Decimal(balance))
        [loaded] = service.list_for_export(filters)
        assert loaded.position(day(as_of))[0] == status
        assert getattr(service.get_status_counts(day(as_of)), status) == 1


def test_a_vendor_payment_has_its_own_number(db, vendor):
    expense = make_expense(db, vendor)
    first = pay_vendor(db, expense, "30.00")
    second = pay_vendor(db, expense, "90.00")
    assert (first.payment_number, second.payment_number) == ("VP-0001", "VP-0002")
    assert (expense.balance_due, expense.status) == (Decimal("-20.00"), "paid")


def test_a_payment_is_dated_between_the_expense_and_today(db, vendor):
    expense = make_expense(db, vendor, dated=-3)
    for dated in (-4, 1):
        with pytest.raises(BadRequestException):
            pay_vendor(db, expense, "10.00", dated=dated)
    with pytest.raises(BadRequestException, match="reference is required"):
        pay_vendor(db, expense, "10.00", reference=None)
    pay_vendor(db, expense, "10.00", reference=None, payment_method=PaymentMethod.CASH)


def test_already_paid_also_records_the_payment(db, vendor):
    expense = make_expense(
        db, vendor, payment={"payment_method": "mobile_money", "reference": "QK7"}
    )
    [payment] = expense.payments
    assert (payment.payment_number, payment.amount, payment.reference) == (
        "VP-0001",
        expense.total_due,
        "QK7",
    )
    assert expense.status == "paid"


def test_cancel_needs_no_payments(db, vendor):
    expense = make_expense(db, vendor)
    pay_vendor(db, expense, "1.00")
    with pytest.raises(BadRequestException):
        expenses(db).cancel(expense.id)

    other = make_expense(db, vendor)
    expenses(db).cancel(other.id)
    assert other.status == "canceled"
    with pytest.raises(BadRequestException):
        pay_vendor(db, other, "1.00")
    with pytest.raises(BadRequestException):
        expenses(db).update(other.id, ExpenseUpdate(notes="x"), other.version)


def test_a_part_paid_expense_is_edited_and_its_balance_follows(db, vendor):
    expense = make_expense(db, vendor)
    pay_vendor(db, expense, "40.00")
    service = expenses(db)
    service.update(
        expense.id, ExpenseUpdate(line_items=[line("70.00")]), expense.version
    )
    assert (expense.total_due, expense.balance_due) == (
        Decimal("70.00"),
        Decimal("30.00"),
    )
    with pytest.raises(BadRequestException, match="already paid"):
        service.update(
            expense.id, ExpenseUpdate(line_items=[line("39.99")]), expense.version
        )
    pay_vendor(db, expense, "30.00")
    with pytest.raises(BadRequestException, match="because it is paid"):
        service.update(expense.id, ExpenseUpdate(notes="x"), expense.version)


def test_an_expense_cannot_be_in_the_future_or_worth_nothing(db, vendor):
    with pytest.raises(BadRequestException):
        make_expense(db, vendor, dated=1)
    with pytest.raises(AppException):
        make_expense(db, vendor, lines=[line("0.00")])


# Exports


def _sheet(content: bytes) -> list[tuple]:
    return list(load_workbook(io.BytesIO(content)).active.iter_rows(values_only=True))


def test_the_expense_export_has_the_agreed_columns(db, vendor):
    order = make_order(db, vendor, "sent", dated=-2)
    expense = bill(db, order, vendor_reference="=1+1", bill_date=day(-2))
    pay_vendor(db, expense, "40.00", dated=-1)
    rows = expenses(db).list_for_export()
    header, row = _sheet(ExcelExporter().export_expenses(rows))
    assert header == (
        "Expense",
        "Date",
        "Due",
        "Vendor",
        "Category",
        "Description",
        "Vendor ref.",
        "PO",
        "Currency",
        "Amount",
        "Paid",
        "Balance",
        "Status",
        "Method",
    )
    assert (row[0], row[6], row[7]) == (
        expense.expense_reference,
        "'=1+1",
        order.po_reference,
    )
    assert row[9:] == (100, 40, 60, "Partially paid", "Bank transfer")
    _, before = _sheet(ExcelExporter().export_expenses(rows, as_of=day(-2)))
    assert before[10:13] == (0, 100, "Unpaid")


def test_the_order_export_has_the_agreed_columns(db, vendor):
    order = make_order(db, vendor, "sent", lines=TEN_UNITS, vendor_reference="Q-9")
    receive(db, order, 2.5)
    bill(db, order)
    header, row = _sheet(
        ExcelExporter().export_purchase_orders(orders(db).list_for_export())
    )
    assert header == (
        "PO",
        "Order date",
        "Deliver by",
        "Vendor",
        "Reference",
        "Currency",
        "Total",
        "Received",
        "Billed",
        "Status",
    )
    assert row[4:] == ("Q-9", "KES", 1000, "2.5/10", 250, "Partially received")


# Double submission


@postgres_only
@pytest.mark.parametrize("action", ["receive", "bill", "pay", "mark_paid"])
def test_the_same_click_twice_counts_once(db, vendor, action):
    order = make_order(db, vendor, "sent", lines=TEN_UNITS)
    expense = make_expense(db, vendor)
    db.commit()
    order_id, order_version = order.id, order.version
    expense_id, expense_version = expense.id, expense.version
    line_id = order.line_items[0].id
    db.commit()
    start = threading.Barrier(2)
    results: list[str] = []

    def click() -> None:
        with TestingSessionLocal() as session:
            calls = {
                "receive": lambda: orders(session).receive(
                    order_id,
                    PurchaseOrderReceive(lines=[{"line_id": line_id, "quantity": 5}]),
                    order_version,
                ),
                "bill": lambda: orders(session).bill(
                    order_id, PurchaseOrderBill(), order_version
                ),
                "pay": lambda: expenses(session).record_payment(
                    expense_id,
                    ExpensePaymentCreate(amount=Decimal("100.00"), payment_date=day(0)),
                    expected_version=expense_version,
                ),
                "mark_paid": lambda: expenses(session).mark_as_paid(expense_id),
            }
            start.wait()
            try:
                calls[action]()
                session.commit()
                results.append("done")
            except AppException as refused:
                session.rollback()
                results.append(str(refused.status_code))

    threads = [threading.Thread(target=click) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(results) == (
        ["done", "done"] if action == "mark_paid" else ["409", "done"]
    )
    db.expire_all()
    if action == "receive":
        assert db.get(PurchaseOrder, order_id).quantity_received == 5
    elif action == "bill":
        billed = db.query(Expense).filter(Expense.purchase_order_id == order_id)
        assert billed.count() == 1
    else:
        paid = db.query(func.sum(ExpensePayment.amount)).scalar()
        assert paid == Decimal("100.00")


# Several organisations


def test_numbers_restart_in_each_organisation(db):
    beta = create_organisation(db, "Beta", "beta")
    for organisation_id in (FIRST_ORGANISATION_ID, beta.id):
        with tenancy.organisation_scope(organisation_id, db):
            vendor = make_vendor(db, "Same Name")
            payment = pay_vendor(db, make_expense(db, vendor), "1.00")
            assert vendor.vendor_code == "VEN-0001"
            assert payment.payment_number == "VP-0001"
            db.commit()


# HTTP


@pytest.fixture
def api(client, db):
    people = {}
    for role in ("admin", "member"):
        people[role] = User(
            email=f"{role}@purchases.test",
            password_hash="x",
            first_name="Ada",
            last_name="Obi",
            role=role,
        )
        db.add(people[role])
    db.commit()
    headers = {role: auth_headers(user) for role, user in people.items()}

    def call(method: str, path: str, status: int = 200, role="admin", **kwargs):
        response = client.request(
            method, f"/api/v1{path}", headers=headers[role], **kwargs
        )
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    return call


def test_the_whole_flow_over_http(api, db):
    vendor = api(
        "POST",
        "/vendors",
        201,
        json={"vendorName": "Api Ltd", "currency": "KES", "category": "Hardware"},
    )
    order = api(
        "POST",
        "/purchase-orders",
        201,
        role="member",
        json={
            "vendorId": vendor["id"],
            "orderDate": str(day(0)),
            "deliveryDate": str(day(7)),
            "vendorReference": "Q-1",
            "discountPercentage": "10",
            "lineItems": [
                {"itemName": "Laptop", "quantity": "2", "unitPrice": "500.00"}
            ],
        },
    )
    assert (order["total"], order["status"]) == ("900.00", "draft")
    assert "amount_paid" not in order
    path = f"/purchase-orders/{order['id']}"

    order = api("POST", f"{path}/submit", role="member")
    seen = {"expectedVersion": order["version"]}
    for action in ("approve", "reject", "cancel"):
        api("POST", f"{path}/{action}", 403, role="member", params=seen)
    api("POST", f"{path}/approve", 422)
    order = api("POST", f"{path}/approve", params=seen)
    assert order["status"] == "approved"

    body = {"lines": [{"lineId": order["line_items"][0]["id"], "quantity": "1"}]}
    order = api(
        "POST",
        f"{path}/receive",
        role="member",
        params={"expectedVersion": order["version"]},
        json=body,
    )
    assert (order["status"], order["can_bill"]) == ("partial", True)
    seen = {"expectedVersion": order["version"]}
    api("POST", f"{path}/bill", 403, role="member", params=seen, json={})
    expense = api("POST", f"{path}/bill", 201, params=seen, json={})
    assert (expense["total_due"], expense["category"]) == ("450.00", "Hardware")
    api("POST", f"{path}/bill", 409, params=seen, json={})

    api("POST", f"/expenses/{expense['id']}/cancel", 403, role="member")
    api(
        "POST",
        f"/expenses/{expense['id']}/cancel",
        params={"expectedVersion": expense["version"]},
    )
    assert api("GET", path)["can_bill"] is True
    for gone in ("payments", "pdf/statement"):
        api("GET", f"{path}/{gone}", 404)


def test_another_organisations_purchases_do_not_exist_here(api, db):
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        vendor = make_vendor(db)
        order = make_order(db, vendor, "sent")
        line_id = str(order.line_items[0].id)
        expense = make_expense(db, vendor)
        vendor_id, order_id, expense_id = vendor.id, order.id, expense.id
        db.commit()

    version = {"expectedVersion": 1}
    api("GET", f"/vendors/{vendor_id}", 404)
    api("GET", f"/expenses/{expense_id}", 404)
    api("POST", f"/expenses/{expense_id}/cancel", 404, params=version)
    path = f"/purchase-orders/{order_id}"
    api("GET", path, 404)
    for action, body in (
        ("submit", None),
        ("approve", None),
        ("reject", None),
        ("cancel", None),
        ("bill", {}),
        ("receive", {"lines": [{"lineId": line_id, "quantity": 1}]}),
    ):
        api("POST", f"{path}/{action}", 404, params=version, json=body)
    assert api("GET", "/purchase-orders/counts")["all"] == 0
    assert api("GET", "/expenses/counts")["all"] == 0


def test_the_retired_overdue_job_still_answers(client, monkeypatch):
    from app.lib.config import settings

    monkeypatch.setattr(settings, "INTERNAL_API_SECRET", "s3cret")
    response = client.post(
        "/api/v1/expenses/internal/transition-overdue",
        headers={"X-Internal-Secret": "s3cret"},
    )
    assert response.status_code == 200
    assert response.json()["transitioned"] == 0


def test_status_names_match_the_spec():
    assert {s.value for s in PurchaseOrderStatus} == set(STATES)
