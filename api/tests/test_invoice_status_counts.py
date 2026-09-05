"""Invoice status counts reconcile with the stored status column.

Regression cover for the Invoices tab bug: the counts derived ``overdue``
from ``due_date`` over sent/partial/overdue rows. Overdue is a stored
status (the internal transition-overdue job sets it), so a sent or partial
invoice that is merely past due — not yet transitioned — was counted in
both its own bucket and overdue, and the buckets no longer summed to
``all``. Counts must read the stored status, one bucket per invoice.
"""

from datetime import date, timedelta
from decimal import Decimal

from app.constants.enums import Currency, CustomerStatus, InvoiceStatus
from app.modules.customers.models import Customer
from app.modules.invoices.models import Invoice
from app.modules.invoices.service import InvoiceService


def _customer(db, email="invoice-counts@acme.test") -> Customer:
    c = Customer(
        customer_type="business",
        company_name="Acme",
        first_name="Ada",
        last_name="L",
        email=email,
        phone="+254700000000",
        currency=Currency.KES,
        status=CustomerStatus.ACTIVE,
    )
    db.add(c)
    db.flush()
    return c


def _invoice(db, customer, *, status, number, due_offset_days=30) -> Invoice:
    today = date.today()
    due_date = today + timedelta(days=due_offset_days)
    # Schema enforces due_date >= transaction_date, so anchor the transaction
    # before the due date when the invoice is past due.
    transaction_date = min(today, due_date - timedelta(days=30))
    balance = (
        Decimal("0.00") if status == InvoiceStatus.PAID else Decimal("100.00")
    )
    inv = Invoice(
        invoice_number=number,
        invoice_reference=number.replace("INV", "IN"),
        customer_id=customer.id,
        transaction_date=transaction_date,
        due_date=due_date,
        currency=Currency.KES,
        status=status,
        subtotal=Decimal("100.00"),
        tax_total=Decimal("0.00"),
        total_due=Decimal("100.00"),
        amount_paid=Decimal("100.00") - balance,
        balance_due=balance,
    )
    db.add(inv)
    db.flush()
    return inv


def test_counts_match_stored_status_and_sum_to_all(db):
    customer = _customer(db)
    _invoice(db, customer, status=InvoiceStatus.DRAFT, number="INV-C-DRAFT")
    _invoice(db, customer, status=InvoiceStatus.SENT, number="INV-C-SENT")
    _invoice(db, customer, status=InvoiceStatus.PARTIAL, number="INV-C-PART")
    _invoice(db, customer, status=InvoiceStatus.PAID, number="INV-C-PAID")
    _invoice(
        db,
        customer,
        status=InvoiceStatus.OVERDUE,
        number="INV-C-OD",
        due_offset_days=-10,
    )
    _invoice(db, customer, status=InvoiceStatus.CANCELED, number="INV-C-CAN")

    counts = InvoiceService(db).get_status_counts()

    assert counts.draft == 1
    assert counts.sent == 1
    assert counts.partial == 1
    assert counts.paid == 1
    assert counts.overdue == 1
    assert counts.canceled == 1
    assert counts.all == 6
    # The invariant the bug broke: one bucket per invoice, buckets sum to all.
    assert (
        counts.draft
        + counts.sent
        + counts.partial
        + counts.paid
        + counts.overdue
        + counts.canceled
        == counts.all
    )


def test_past_due_sent_is_not_counted_as_overdue(db):
    """A SENT invoice past its due date but not yet transitioned by the
    overdue job stays in `sent` — overdue is a stored status, so it must
    not be double-counted as overdue."""
    customer = _customer(db, email="invoice-pastdue@acme.test")
    _invoice(
        db,
        customer,
        status=InvoiceStatus.SENT,
        number="INV-PD-SENT",
        due_offset_days=-5,
    )

    counts = InvoiceService(db).get_status_counts()

    assert counts.sent == 1
    assert counts.overdue == 0
    assert counts.all == 1
