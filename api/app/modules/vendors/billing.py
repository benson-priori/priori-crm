"""Vendor rules the purchase documents depend on.

Every write that reads a vendor's currency or status goes through the row lock
here, so the currency cannot change while a document that pins it is saved.

Lock order across the purchase modules: expense, then purchase order, then
vendor.
"""

import uuid
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.common.database import lock_rows
from app.common.document_service import document_settings
from app.common.exceptions import BadRequestException, NotFoundException
from app.constants.enums import ExpenseStatus, VendorStatus
from app.modules.vendors.models import Vendor
from app.modules.vendors.schemas import VendorBalance


def lock_billable_vendor(db: Session, vendor_id: uuid.UUID, noun: str) -> Vendor:
    """The locked vendor a new ``noun`` is for: must exist and be active."""
    vendor = next(iter(lock_rows(db, Vendor, vendor_id)), None)
    if vendor is None:
        raise NotFoundException(
            detail=f"Vendor with ID '{vendor_id}' not found",
            resource="vendor",
        )
    if vendor.status != VendorStatus.ACTIVE:
        raise BadRequestException(
            detail=f"Cannot create {noun} for inactive vendor: {vendor.vendor_name}",
            field="vendor_id",
        )
    return vendor


def terms_due_date(db: Session, vendor: Vendor, start: date) -> date:
    """When a bill dated ``start`` falls due on the vendor's terms."""
    days = vendor.payment_terms_days
    if days is None:
        days = document_settings(db).expense_due_days
    return start + timedelta(days=days)


def _owed() -> Select[Any]:
    """``(vendor, currency, unpaid, overdue)`` where something is owed.

    An overpaid expense owes nothing. Its credit does not reduce what is owed
    on the others here; the statement shows it as one line.
    """
    from app.modules.expenses.models import Expense

    late = func.sum(Expense.balance_due).filter(Expense.status == ExpenseStatus.OVERDUE)
    return (
        select(
            Expense.vendor_id,
            Expense.currency,
            func.sum(Expense.balance_due),
            func.coalesce(late, Decimal("0.00")),
        )
        .where(Expense.is_posted, Expense.balance_due > 0)
        .group_by(Expense.vendor_id, Expense.currency)
    )


def owed_vendor_ids(*, overdue: bool = False) -> Select[Any]:
    """Vendors something is owed to, or is overdue, in whichever currency."""
    from app.modules.expenses.models import Expense

    owed = _owed().with_only_columns(Expense.vendor_id)
    return owed.where(Expense.status == ExpenseStatus.OVERDUE) if overdue else owed


def _own_first(vendor: Vendor, currencies: Iterable[str]) -> list[str]:
    return sorted(set(currencies), key=lambda code: (code != vendor.currency, code))


def balances(db: Session, *vendors: Vendor) -> dict[uuid.UUID, list[VendorBalance]]:
    """What is owed to each vendor, by currency; nothing for what is settled."""
    from app.modules.expenses.models import Expense

    found: dict[uuid.UUID, dict[str, VendorBalance]] = {v.id: {} for v in vendors}
    if found:
        for vendor_id, currency, unpaid, late in db.execute(
            _owed().where(Expense.vendor_id.in_(found))
        ):
            found[vendor_id][currency] = VendorBalance(
                currency=currency, unpaid=unpaid, overdue=late
            )
    return {
        v.id: [found[v.id][code] for code in _own_first(v, found[v.id])]
        for v in vendors
    }


def own_balance(vendor: Vendor, owed: list[VendorBalance]) -> VendorBalance:
    """The part of ``owed`` in the vendor's own currency."""
    nothing = VendorBalance(
        currency=vendor.currency, unpaid=Decimal("0.00"), overdue=Decimal("0.00")
    )
    return next((b for b in owed if b.currency == vendor.currency), nothing)


def currencies_used(db: Session, vendor: Vendor) -> list[str]:
    """The vendor's own currency, then any other they have expenses in.

    A vendor has one currency. Only those from before that rule have more.
    """
    from app.modules.expenses.models import Expense

    used = db.scalars(
        select(Expense.currency)
        .where(Expense.vendor_id == vendor.id, Expense.is_posted)
        .distinct()
    )
    return _own_first(vendor, {vendor.currency, *used})
