"""Builders for the purchases tests: real vendors, orders and expenses."""

from decimal import Decimal
from itertools import count

from app.constants.enums import PaymentMethod, UserRole
from app.modules.auth.models import User
from app.modules.expenses.models import Expense, ExpensePayment
from app.modules.expenses.schemas import ExpenseCreate, ExpensePaymentCreate
from app.modules.expenses.service import ExpenseService
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.purchase_orders.schemas import (
    PurchaseOrderBill,
    PurchaseOrderCreate,
    PurchaseOrderReceive,
)
from app.modules.purchase_orders.service import PurchaseOrderService
from app.modules.vendors.models import Vendor
from app.modules.vendors.schemas import VendorCreate
from app.modules.vendors.service import VendorService
from tests.sales_helpers import day, line

_names = count(1)


def orders(db, role: UserRole | None = UserRole.ADMIN) -> PurchaseOrderService:
    """The service acting as someone with ``role``."""
    return PurchaseOrderService(db, current_user=User(role=role) if role else None)


def expenses(db, role: UserRole | None = UserRole.ADMIN) -> ExpenseService:
    return ExpenseService(db, current_user=User(role=role) if role else None)


def make_vendor(db, name: str | None = None, **values) -> Vendor:
    data = {
        "vendor_name": name or f"Vendor {next(_names)}",
        "currency": "KES",
        **values,
    }
    return VendorService(db).create(VendorCreate(**data))


def make_order(
    db,
    vendor: Vendor,
    status: str = "draft",
    *,
    dated: int = 0,
    deliver: int = 7,
    lines: list[dict] | None = None,
    **values,
) -> PurchaseOrder:
    """An order taken through the workflow up to ``status``."""
    service = orders(db)
    order = service.create(
        PurchaseOrderCreate(
            vendor_id=vendor.id,
            order_date=day(dated),
            delivery_date=day(deliver),
            line_items=lines or [line()],
            **values,
        )
    )
    if status == "draft":
        return order
    service.submit(order.id)
    if status == "pending":
        return order
    if status == "canceled":
        return service.cancel(order.id)
    service.approve(order.id, order.version)
    if status == "approved":
        return order
    service.mark_as_sent(order.id)
    if status == "sent":
        return order
    ordered = [item.quantity for item in order.line_items]
    receive(db, order, *(q / 2 for q in ordered) if status == "partial" else ordered)
    return order


def receive(db, order: PurchaseOrder, *quantities, dated: int = 0) -> PurchaseOrder:
    """Receive ``quantities`` of the order's lines, in their order."""
    return orders(db).receive(
        order.id,
        PurchaseOrderReceive(
            received_on=day(dated),
            lines=[
                {"line_id": item.id, "quantity": Decimal(str(quantity))}
                for item, quantity in zip(order.line_items, quantities, strict=False)
            ],
        ),
        order.version,
    )


def bill(db, order: PurchaseOrder, **values) -> Expense:
    return orders(db).bill(order.id, PurchaseOrderBill(**values), order.version)


def make_expense(
    db,
    vendor: Vendor,
    *,
    dated: int = 0,
    due: int = 30,
    lines: list[dict] | None = None,
    **values,
) -> Expense:
    """An expense dated and due ``dated``/``due`` days from today."""
    return expenses(db).create(
        ExpenseCreate(
            vendor_id=vendor.id,
            expense_date=day(dated),
            due_date=day(due),
            line_items=lines or [line()],
            **values,
        )
    )


def pay_vendor(
    db, expense: Expense, amount: str, dated: int = 0, **values
) -> ExpensePayment:
    data = {
        "amount": Decimal(amount),
        "payment_date": day(dated),
        "payment_method": PaymentMethod.BANK_TRANSFER,
        "reference": "TRX-1",
        **values,
    }
    return expenses(db).record_payment(expense.id, ExpensePaymentCreate(**data))
