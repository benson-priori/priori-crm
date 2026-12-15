"""Period presets, and the builders the dashboard tests share.

The income statement and the cashflow are tested in ``test_reports.py``.
"""

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.common.exceptions import BadRequestException
from app.modules.customers.models import Customer
from app.modules.expenses.models import Expense, ExpenseLineItem
from app.modules.invoices.models import Invoice, InvoiceLineItem
from app.modules.statements.schemas import RangePreset, ResolvedPeriod
from app.modules.vendors.models import Vendor

# Period resolution (pure, no DB)


@pytest.mark.no_db
class TestPeriodResolution:
    def test_custom_requires_both_dates(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(RangePreset.CUSTOM, date(2026, 1, 1), None)
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(RangePreset.CUSTOM, None, date(2026, 1, 31))

    def test_custom_from_after_to_rejected(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(
                RangePreset.CUSTOM, date(2026, 2, 1), date(2026, 1, 1)
            )

    def test_custom_range_too_long_rejected(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(
                RangePreset.CUSTOM, date(2010, 1, 1), date(2026, 1, 1)
            )

    def test_dates_rejected_for_presets(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(
                RangePreset.THIS_MONTH, date(2026, 1, 1), date(2026, 1, 31)
            )

    def test_last_month_across_year_boundary(self):
        period = ResolvedPeriod.resolve(RangePreset.LAST_MONTH, today=date(2026, 1, 15))
        assert period.date_from == date(2025, 12, 1)
        assert period.date_to == date(2025, 12, 31)
        # Previous window: equal length (31 days), ending the day before.
        assert period.previous_date_to == date(2025, 11, 30)
        assert period.previous_date_from == date(2025, 10, 31)

    def test_previous_window_is_adjacent_and_equal_length(self):
        period = ResolvedPeriod.resolve(
            RangePreset.LAST_7_DAYS, today=date(2026, 6, 10)
        )
        assert period.date_from == date(2026, 6, 4)
        assert period.date_to == date(2026, 6, 10)
        assert period.previous_date_to == period.date_from - timedelta(days=1)
        current_len = (period.date_to - period.date_from).days
        previous_len = (period.previous_date_to - period.previous_date_from).days
        assert current_len == previous_len == 6

    def test_this_quarter_starts_on_quarter_month(self):
        period = ResolvedPeriod.resolve(
            RangePreset.THIS_QUARTER, today=date(2026, 5, 20)
        )
        assert period.date_from == date(2026, 4, 1)
        assert period.date_to == date(2026, 5, 20)

    def test_this_year_previous_window(self):
        period = ResolvedPeriod.resolve(RangePreset.THIS_YEAR, today=date(2026, 3, 1))
        assert period.date_from == date(2026, 1, 1)
        assert period.previous_date_to == date(2025, 12, 31)


# Shared DB fixtures / helpers


PERIOD = ResolvedPeriod.resolve(
    RangePreset.CUSTOM, date(2025, 10, 1), date(2025, 10, 31)
)


def _customer(db, name="Acme Ltd"):
    customer = Customer(
        customer_type="business",
        company_name=name,
        first_name="Jane",
        last_name="Doe",
        email=f"{uuid4().hex}@example.com",
        phone="0700000000",
        currency="KES",
    )
    db.add(customer)
    db.flush()
    return customer


def _vendor(db, name="CloudHost Ltd"):
    vendor = Vendor(vendor_name=name, status="active", currency="KES")
    db.add(vendor)
    db.flush()
    return vendor


def _invoice(db, customer, txn_date, lines, status="paid", currency="KES"):
    """Create an invoice with no-tax line items. lines: [(name, amount)]."""
    subtotal = sum((amount for _, amount in lines), Decimal("0.00"))
    invoice = Invoice(
        invoice_number=f"INV-{uuid4().hex[:12]}",
        invoice_reference=f"IN-{uuid4().hex[:8]}",
        customer_id=customer.id,
        transaction_date=txn_date,
        due_date=txn_date + timedelta(days=30),
        status=status,
        currency=currency,
        subtotal=subtotal,
        tax_total=Decimal("0.00"),
        total_due=subtotal,
        amount_paid=subtotal if status == "paid" else Decimal("0.00"),
        balance_due=Decimal("0.00") if status == "paid" else subtotal,
    )
    db.add(invoice)
    db.flush()
    for line_number, (name, amount) in enumerate(lines, start=1):
        db.add(
            InvoiceLineItem(
                invoice_id=invoice.id,
                line_number=line_number,
                item_name=name,
                description=f"{name} work",
                quantity=Decimal("1.00"),
                unit_price=amount,
                line_total=amount,
                tax_type="no_tax",
                tax_amount=Decimal("0.00"),
            )
        )
    db.flush()
    return invoice


def _expense(db, vendor, exp_date, lines, status="paid", currency="KES"):
    """Create an expense with no-tax line items. lines: [(name, amount)]."""
    subtotal = sum((amount for _, amount in lines), Decimal("0.00"))
    expense = Expense(
        expense_number=f"EXP-{uuid4().hex[:12]}",
        expense_reference=f"EX-{uuid4().hex[:8]}",
        vendor_id=vendor.id,
        expense_date=exp_date,
        due_date=exp_date + timedelta(days=14),
        status=status,
        currency=currency,
        subtotal=subtotal,
        tax_total=Decimal("0.00"),
        total_due=subtotal,
        amount_paid=subtotal if status == "paid" else Decimal("0.00"),
        balance_due=Decimal("0.00") if status == "paid" else subtotal,
    )
    db.add(expense)
    db.flush()
    for line_number, (name, amount) in enumerate(lines, start=1):
        db.add(
            ExpenseLineItem(
                expense_id=expense.id,
                line_number=line_number,
                item_name=name,
                description=f"{name} cost",
                quantity=Decimal("1.00"),
                unit_price=amount,
                line_total=amount,
                tax_type="no_tax",
                tax_amount=Decimal("0.00"),
            )
        )
    db.flush()
    return expense


def _seed_october(db):
    """Standard dataset: Oct 2025 (current) + Sep 2025 (previous window)."""
    customer = _customer(db)
    vendor = _vendor(db)
    inv1 = _invoice(
        db, customer, date(2025, 10, 10), [("Consulting", Decimal("1000.00"))]
    )
    inv2 = _invoice(
        db,
        customer,
        date(2025, 10, 12),
        [("Consulting", Decimal("500.00")), ("Licensing", Decimal("250.00"))],
    )
    exp1 = _expense(db, vendor, date(2025, 10, 15), [("Cloud", Decimal("300.00"))])
    # Previous window (PERIOD.previous_*: 2025-08-31 .. 2025-09-30)
    _invoice(db, customer, date(2025, 9, 10), [("Consulting", Decimal("800.00"))])
    _expense(db, vendor, date(2025, 9, 12), [("Cloud", Decimal("100.00"))])
    db.commit()
    return customer, vendor, inv1, inv2, exp1
