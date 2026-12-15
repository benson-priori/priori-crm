"""Recording customer payments: locking, validation and what follows from it."""

from decimal import Decimal
from unittest.mock import patch

import pytest

from app.common.exceptions import BadRequestException
from app.constants.enums import InvoiceStatus, PaymentMethod
from app.modules.invoices.service import InvoiceService
from tests.sales_helpers import day, make_customer, make_invoice, pay


@pytest.fixture
def customer(db):
    return make_customer(db)


def test_the_invoice_row_is_locked(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    with patch.object(
        InvoiceService, "_get_locked", autospec=True, return_value=invoice
    ) as locked:
        pay(db, invoice, "40.00")
    locked.assert_called_once()


def test_a_part_payment_shows_as_partial(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    version = invoice.version
    pay(db, invoice, "40.00")
    assert invoice.status == InvoiceStatus.PARTIAL
    assert invoice.balance_due == Decimal("60.00")
    assert invoice.version == version + 1
    assert invoice.paid_at is None
    assert customer.balance == Decimal("60.00")


def test_a_full_payment_shows_as_paid(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    pay(db, invoice, "40.00")
    pay(db, invoice, "60.00")
    assert invoice.status == InvoiceStatus.PAID
    assert invoice.balance_due == Decimal("0.00")
    assert invoice.paid_at is not None
    assert customer.balance == Decimal("0.00")


def test_an_overpayment_is_accepted_and_shows_the_credit(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    pay(db, invoice, "150.00")
    assert invoice.status == InvoiceStatus.PAID
    assert invoice.balance_due == Decimal("-50.00")
    # The stored customer balance stops at zero.
    assert customer.balance == Decimal("0.00")


def test_drafts_and_cancelled_invoices_take_no_payment(db, customer):
    invoice = make_invoice(db, customer)
    with pytest.raises(BadRequestException, match="draft"):
        pay(db, invoice, "10.00")
    InvoiceService(db).cancel_invoice(invoice.id)
    with pytest.raises(BadRequestException, match="canceled"):
        pay(db, invoice, "10.00")


def test_the_date_runs_from_the_invoice_date_to_today(db, customer):
    invoice = make_invoice(db, customer, sent=True, dated=-5)
    with pytest.raises(BadRequestException, match="before the invoice date"):
        pay(db, invoice, "10.00", dated=-6)
    with pytest.raises(BadRequestException, match="future"):
        pay(db, invoice, "10.00", dated=1)
    assert pay(db, invoice, "10.00", dated=-5).payment_date == day(-5)
    assert pay(db, invoice, "10.00", dated=0).payment_date == day(0)
    assert invoice.amount_paid == Decimal("20.00")


@pytest.mark.parametrize("reference", [None, "", "   "])
def test_a_reference_is_required_unless_cash(db, customer, reference):
    invoice = make_invoice(db, customer, sent=True)
    for method in PaymentMethod:
        if method == PaymentMethod.CASH:
            continue
        with pytest.raises(BadRequestException, match="reference is required"):
            pay(db, invoice, "10.00", payment_method=method, reference=reference)
    assert pay(
        db, invoice, "10.00", payment_method=PaymentMethod.CASH, reference=reference
    )


def test_payments_are_numbered_in_order(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    numbers = [pay(db, invoice, "10.00").payment_number for _ in range(3)]
    assert numbers == ["PMT-0001", "PMT-0002", "PMT-0003"]
