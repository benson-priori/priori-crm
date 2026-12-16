"""Customer balances leave out other currencies, up and down."""

import pytest

from tests.conftest import USING_POSTGRES
from tests.scratch_database import copy_of, template_at
from tests.test_companies_migration import Desk

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(not USING_POSTGRES, reason="migrations need PostgreSQL"),
]

BEFORE, AFTER = "b8d9e0f1a2c3", "c9e0f1a2b3d4"


@pytest.fixture
def old():
    with template_at(BEFORE) as template, copy_of(template, Desk) as database:
        yield database


def test_only_mixed_balances_change_and_going_down_restores_them(old):
    numbers = iter(range(1, 100))

    def invoice(customer, currency, due, status="sent"):
        number = f"INV-{next(numbers):03}"
        old.add(
            "invoices",
            customer_id=customer,
            invoice_number=number,
            invoice_reference=number,
            transaction_date="2026-05-01",
            due_date="2026-06-01",
            status=status,
            currency=currency,
            subtotal="500.00",
            total_due="500.00",
            balance_due=due,
        )

    mixed = old.customer("Mixed", balance="150.00")
    invoice(mixed, "KES", "100.00")
    invoice(mixed, "USD", "50.00")
    invoice(mixed, "USD", "70.00", status="draft")
    only_other = old.customer("Dollars", balance="50.00")
    invoice(only_other, "USD", "50.00")
    in_credit = old.customer("Credit", balance="0.00")
    invoice(in_credit, "KES", "-80.00")
    invoice(in_credit, "USD", "30.00")
    # One currency only: left as it is, whatever it says.
    plain = old.customer("Plain", balance="123.00")
    invoice(plain, "KES", "100.00")

    def balances():
        rows = old.run("SELECT id, balance FROM customers")
        return {str(row["id"]): str(row["balance"]) for row in rows}

    before = balances()
    assert "Recomputed 3 customer balances" in old.move("upgrade", AFTER)
    after = balances()
    assert after == {
        str(mixed): "100.00",
        str(only_other): "0.00",
        str(in_credit): "0.00",
        str(plain): "123.00",
    }
    old.move("downgrade", BEFORE)
    assert balances() == before
    old.move("upgrade", AFTER)
    assert balances() == after
