"""What an expense and the purchase order it bills keep in step.

An order line counts what has been billed. Billing adds to the count and
cancelling the expense takes it off again, both under the order's row lock.
"""

import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session, lazyload

from app.common.audit import record_audit_event
from app.modules.expenses.models import Expense
from app.modules.purchase_orders.models import PurchaseOrder, PurchaseOrderLineItem


def lock_order(db: Session, order_id: uuid.UUID) -> PurchaseOrder | None:
    """Lock an order and read it and its lines afresh."""
    db.flush()
    order = (
        db.query(PurchaseOrder)
        .options(lazyload("*"))
        .filter(PurchaseOrder.id == order_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if order is not None:
        # Re-read lines this session may have loaded before the lock.
        db.query(PurchaseOrderLineItem).filter(
            PurchaseOrderLineItem.po_id == order_id
        ).populate_existing().all()
    return order


def release_billed(db: Session, expense: Expense, actor_id: uuid.UUID | None) -> None:
    """Take a cancelled expense's quantities off the order it billed."""
    if expense.purchase_order_id is None:
        return
    billed: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for line in expense.line_items:
        if line.po_line_id is not None:
            billed[line.po_line_id] += line.quantity
    order = lock_order(db, expense.purchase_order_id)
    if order is None:
        return
    for line in order.line_items:
        if line.id in billed:
            line.quantity_billed = max(
                line.quantity_billed - billed[line.id], Decimal("0")
            )
    order.version += 1
    db.flush()
    record_audit_event(
        db,
        actor_id=actor_id,
        entity_type="purchase_order",
        entity_id=order.id,
        action="billing_reversed",
        after={
            "expense_id": str(expense.id),
            "expense_reference": expense.expense_reference,
            "total": str(expense.total_due),
        },
    )
