"""Vendor rules the purchase documents depend on.

Every write that reads a vendor's currency or status goes through the row lock
here, so the currency cannot change while a document that pins it is saved.

Lock order across the purchase modules: expense, then purchase order, then
vendor.
"""

import uuid
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.common.database import lock_rows
from app.common.document_service import document_settings
from app.common.exceptions import BadRequestException, NotFoundException
from app.constants.enums import VendorStatus
from app.modules.vendors.models import Vendor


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
