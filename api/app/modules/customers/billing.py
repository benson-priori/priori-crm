"""Customer rules the sales documents depend on.

Every write that reads a customer's currency or status, or changes what they
owe, goes through the row lock here. That keeps the currency lock and the
balance right when two people work on the same customer at once.

Lock order across the sales modules: invoice, then quote, then customer.
"""

import uuid
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.common.exceptions import BadRequestException, NotFoundException
from app.constants.enums import CustomerStatus
from app.modules.customers.models import Customer


def lock_customers(db: Session, *customer_ids: uuid.UUID) -> list[Customer]:
    """Lock customer rows until the transaction ends and re-read them.

    Always in id order, so two requests that need the same pair of customers
    cannot deadlock. ``key_share`` lets other sessions keep inserting rows
    that merely reference the customer.
    """
    # The session does not autoflush, and populate_existing would discard
    # changes still waiting in memory.
    db.flush()
    return (
        db.query(Customer)
        .filter(Customer.id.in_(set(customer_ids)))
        .order_by(Customer.id)
        .populate_existing()
        .with_for_update(key_share=True)
        .all()
    )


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


def sync_balances(db: Session, *customer_ids: uuid.UUID) -> None:
    """Set each customer's balance to what their issued invoices still owe.

    The rows are locked before the invoices are summed, so of two payments
    on different invoices of one customer the later one sees both. An
    overpaid invoice counts as a credit, but the stored balance stops at
    zero (``ck_customers_balance_non_negative``).
    """
    from app.modules.invoices.models import Invoice

    customers = lock_customers(db, *customer_ids)
    owed = dict(
        db.query(Invoice.customer_id, func.sum(Invoice.balance_due))
        .filter(Invoice.customer_id.in_(set(customer_ids)), Invoice.is_posted)
        .group_by(Invoice.customer_id)
        .tuples()
        .all()
    )
    for customer in customers:
        customer.balance = max(
            Decimal(str(owed.get(customer.id) or 0)), Decimal("0.00")
        )
    db.flush()
