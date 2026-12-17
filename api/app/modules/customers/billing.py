"""Customer rules the sales documents depend on.

Every write that reads a customer's currency or status, or changes what they
owe, goes through the row lock here. That keeps the currency lock and the
balance right when two people work on the same customer at once.

Lock order across the sales modules: invoice, then quote, then customer.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.common.database import lock_rows
from app.common.exceptions import BadRequestException, NotFoundException
from app.constants.enums import CustomerStatus
from app.modules.customers.models import Customer


def lock_customers(db: Session, *customer_ids: uuid.UUID) -> list[Customer]:
    """Lock customer rows until the transaction ends and re-read them."""
    return lock_rows(db, Customer, *customer_ids)


def lock_billable_customer(db: Session, customer_id: uuid.UUID, noun: str) -> Customer:
    """The locked customer a new ``noun`` is for: must exist and be active."""
    customer = next(iter(lock_customers(db, customer_id)), None)
    if customer is None:
        raise NotFoundException(
            detail=f"Customer with ID '{customer_id}' not found",
            resource="customer",
        )
    if customer.status != CustomerStatus.ACTIVE:
        raise BadRequestException(
            detail=f"Cannot create {noun} for inactive customer: {customer.display_name}",
            field="customer_id",
        )
    return customer


def own_first(customer: Customer, currencies: Iterable[str]) -> list[str]:
    """``currencies`` in the order they are shown: the customer's own first."""
    return sorted(set(currencies), key=lambda code: (code != customer.currency, code))


def _owed() -> Select[Any]:
    """``(customer, currency, amount)`` of every balance above zero.

    An overpaid invoice counts as a credit against the others in its currency,
    never against what is owed in another.
    """
    from app.modules.invoices.models import Invoice

    amount = func.sum(Invoice.balance_due)
    return (
        select(Invoice.customer_id, Invoice.currency, amount)
        .where(Invoice.is_posted)
        .group_by(Invoice.customer_id, Invoice.currency)
        .having(amount > 0)
    )


def owing_customer_ids() -> Select[Any]:
    """Customers who owe something, in whichever currency."""
    from app.modules.invoices.models import Invoice

    return _owed().with_only_columns(Invoice.customer_id)


def balances(
    db: Session, *customer_ids: uuid.UUID
) -> dict[uuid.UUID, dict[str, Decimal]]:
    """What each customer owes, by currency; nothing for what is settled."""
    from app.modules.invoices.models import Invoice

    owed: dict[uuid.UUID, dict[str, Decimal]] = defaultdict(dict)
    rows = db.execute(_owed().where(Invoice.customer_id.in_(set(customer_ids))))
    for customer_id, currency, amount in rows:
        owed[customer_id][currency] = amount
    return owed


def sync_balances(db: Session, *customer_ids: uuid.UUID) -> None:
    """Set each customer's balance to what they owe in their own currency.

    What they owe in other currencies is only ever read (:func:`balances`).

    The rows are locked before the invoices are summed, so of two payments
    on different invoices of one customer the later one sees both.
    """
    customers = lock_customers(db, *customer_ids)
    owed = balances(db, *customer_ids)
    for customer in customers:
        customer.balance = owed[customer.id].get(customer.currency, Decimal("0.00"))
    db.flush()
