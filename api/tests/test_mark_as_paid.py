"""Marking an expense as paid records a real payment for what is owed."""

import uuid
from decimal import Decimal

import pytest

from app.common.exceptions import NotFoundException
from app.constants.enums import ExpenseStatus
from tests.purchase_helpers import expenses, make_expense, make_vendor, pay_vendor
from tests.sales_helpers import line


def test_the_whole_balance_becomes_one_payment(db):
    expense = make_expense(db, make_vendor(db), lines=[line("500.00")])

    result = expenses(db).mark_as_paid(expense.id)

    db.refresh(result)
    assert [payment.amount for payment in result.payments] == [Decimal("500.00")]
    assert result.status == ExpenseStatus.PAID
    assert result.amount_paid == result.total_due
    assert result.balance_due == Decimal("0.00")
    assert result.paid_at is not None


def test_only_what_is_still_owed_is_paid(db):
    expense = make_expense(db, make_vendor(db), lines=[line("500.00")])
    pay_vendor(db, expense, "200.00")

    result = expenses(db).mark_as_paid(expense.id)

    db.refresh(result)
    assert sorted(payment.amount for payment in result.payments) == [200, 300]


def test_a_second_click_adds_nothing(db):
    expense = make_expense(db, make_vendor(db))
    expenses(db).mark_as_paid(expense.id)

    result = expenses(db).mark_as_paid(expense.id)

    db.refresh(result)
    assert len(result.payments) == 1
    assert result.status == ExpenseStatus.PAID


def test_an_unknown_expense_is_not_found(db):
    with pytest.raises(NotFoundException):
        expenses(db).mark_as_paid(uuid.uuid4())
