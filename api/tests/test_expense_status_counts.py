"""Expense status counts reconcile with the stored status column.

Regression cover for the Expenses tab bug: the Overdue count was
stored-OVERDUE plus past-due PENDING, but the list's Overdue filter
returns ``status = 'overdue'`` only. So a past-due PENDING expense
inflated the Overdue tab past the rows behind it, and pending + overdue
exceeded ``all``. Counts must read the stored status; a past-due pending
expense stays under Pending until the transition job moves it.

CANCELED stays out of ``all`` (its own tab), mirroring the list view,
which hides canceled expenses from the unfiltered list too.
"""

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from app.constants.enums import Currency, ExpenseStatus
from app.modules.expenses.models import Expense
from app.modules.expenses.service import ExpenseService
from app.modules.vendors.models import Vendor


def _vendor(db) -> Vendor:
    vendor = Vendor(
        vendor_name="Acme Supplies",
        email=f"{uuid4().hex}@vendor.test",
        status="active",
        currency=Currency.KES,
    )
    db.add(vendor)
    db.flush()
    return vendor


def _expense(db, vendor, *, status, due_offset_days=30) -> Expense:
    today = date.today()
    due_date = today + timedelta(days=due_offset_days)
    expense_date = min(today, due_date - timedelta(days=30))
    balance = Decimal("0.00") if status == ExpenseStatus.PAID else Decimal("100.00")
    expense = Expense(
        expense_number=f"EXP-{uuid4().hex[:12]}",
        expense_reference=f"EX-{uuid4().hex[:8]}",
        vendor_id=vendor.id,
        expense_date=expense_date,
        due_date=due_date,
        status=status,
        currency=Currency.KES,
        subtotal=Decimal("100.00"),
        tax_total=Decimal("0.00"),
        total_due=Decimal("100.00"),
        amount_paid=Decimal("100.00") - balance,
        balance_due=balance,
    )
    db.add(expense)
    db.flush()
    return expense


def test_counts_match_stored_status(db):
    vendor = _vendor(db)
    _expense(db, vendor, status=ExpenseStatus.PENDING)
    _expense(db, vendor, status=ExpenseStatus.PAID)
    _expense(db, vendor, status=ExpenseStatus.OVERDUE, due_offset_days=-10)
    _expense(db, vendor, status=ExpenseStatus.CANCELED)

    counts = ExpenseService(db).get_status_counts()

    assert counts.pending == 1
    assert counts.paid == 1
    assert counts.overdue == 1
    assert counts.canceled == 1
    # CANCELED is excluded from `all` by design (mirrors the list view).
    assert counts.all == 3
    assert counts.pending + counts.paid + counts.overdue == counts.all


def test_past_due_pending_stays_pending_not_overdue(db):
    """A PENDING expense past its due date but not yet transitioned by the
    overdue job stays under pending — overdue is a stored status, so it is
    not double-counted, and the Overdue tab matches its status filter."""
    vendor = _vendor(db)
    _expense(db, vendor, status=ExpenseStatus.PENDING, due_offset_days=-5)

    counts = ExpenseService(db).get_status_counts()

    assert counts.pending == 1
    assert counts.overdue == 0
    assert counts.all == 1
