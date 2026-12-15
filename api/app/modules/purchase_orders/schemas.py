"""
Pydantic schemas for the Purchase Orders API.

Currency and the compliance reference come from the vendor, so neither can be
written. A purchase order takes no payments: billing it creates an expense.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.common.reporting_time import reporting_date
from app.common.validators import empty_str_to_none as normalize_empty_str
from app.constants.enums import (
    PurchaseCategory,
    PurchaseOrderStatus,
    TaxType,
)

# TERMS & CONDITIONS length cap.
MAX_TERMS_AND_CONDITIONS_LENGTH = 2000


# DOCUMENT SCHEMAS


class PurchaseOrderDocumentResponse(BaseModel):
    """Document attachment in API responses.

    ``storage_key`` is intentionally excluded — it is an internal object
    path that must never be sent to clients (security gate F). ``file_size_kb``
    is a model @property surfaced via ``from_attributes`` so the list view can
    show the size in KB without the frontend re-deriving it.
    """

    id: UUID
    po_id: UUID
    filename: str
    file_size_bytes: int
    file_size_kb: float  # @property on the model — readable via from_attributes
    mime_type: str
    source: str
    document_type: str
    uploaded_at: datetime
    uploaded_by: UUID | None = None

    model_config = {"from_attributes": True}


# VENDOR SUMMARY


class VendorSummary(BaseModel):
    """Vendor fields surfaced on purchase-order responses.

    Mirrors the Expenses VendorSummary. ``email`` is included because the
    PO Send flow resolves the recipient from the vendor.
    """

    id: UUID
    vendor_name: str
    email: str | None = None
    phone_primary: str | None = None
    phone_secondary: str | None = None
    # Vendor's currency is the single source of truth for the PO currency
    # (pinned server-side on create). Surfaced so the editor preview can
    # display the right symbol without a separate vendor fetch.
    currency: str | None = None

    model_config = {"from_attributes": True}


# LINE ITEM SCHEMAS


class PurchaseOrderLineItemCreate(BaseModel):
    """Payload for a single PO line item — used on create and full line-item
    replace, and as the input to the calculation-preview endpoint.

    Same fields as ExpenseLineItemCreate, so billing copies lines as they are.
    """

    item_name: str = Field(
        ...,
        min_length=1,
        max_length=500,
        alias="itemName",
        description="Product or service name",
    )
    # Optional. Defaults to "" so the NOT NULL column and every str
    # consumer are unaffected.
    description: str = Field(
        "",
        max_length=2000,
        description="Detailed description of the line item (optional)",
    )
    quantity: Decimal = Field(
        ...,
        gt=0,
        decimal_places=2,
        description="Quantity — must be greater than zero",
    )
    unit_price: Decimal = Field(
        ...,
        ge=0,
        decimal_places=2,
        alias="unitPrice",
        description="Price per unit — zero allowed for zero-rated items",
    )
    tax_type: TaxType = Field(
        default=TaxType.NO_TAX,
        alias="taxType",
        description="Tax on this line. Ignored when VAT is on for the order.",
    )

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "itemName": "Steel bolts M8",
                "description": "Box of 500 grade-8.8 bolts",
                "quantity": 10,
                "unitPrice": 1200.00,
                "taxType": "vat_16",
            }
        },
    }


class PurchaseOrderLineItemResponse(BaseModel):
    """Line item in API responses — mirrors ExpenseLineItemResponse."""

    id: UUID
    line_number: int
    item_name: str
    description: str
    quantity: Decimal
    quantity_received: Decimal
    quantity_billed: Decimal
    unit_price: Decimal
    line_total: Decimal
    tax_type: str
    tax_amount: Decimal
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# REQUEST SCHEMAS


class PurchaseOrderCreate(BaseModel):
    """Payload for creating a new purchase order (always starts as DRAFT).

    Mirrors ExpenseCreate adapted to the PO domain: ``order_date`` replaces
    ``expense_date`` and ``delivery_date`` is optional (and, when set, must be
    on or after ``order_date`` — also DB-enforced via a CHECK constraint).

    Deliberately excluded from the writable surface (derived server-side):
    - ``currency`` — pinned to the selected vendor's currency in the service;
    - ``compliance_ref`` — the eTIMS / compliance reference is taken from the
      vendor (its tax_id_pin) in the service, never client-supplied;
    - ``is_recurring`` — the recurring flag has been removed from the PO
      create flow (always persists False).
    """

    vendor_id: UUID = Field(
        ...,
        alias="vendorId",
        description="Vendor this purchase order is raised against — required",
    )
    order_date: date = Field(
        default_factory=reporting_date,
        alias="orderDate",
        description="Date the purchase order was raised",
    )
    delivery_date: date | None = Field(
        None,
        alias="deliveryDate",
        description="Expected delivery date — if set must be on or after order_date",
    )
    line_items: list[PurchaseOrderLineItemCreate] = Field(
        ...,
        min_length=1,
        alias="lineItems",
        description="At least one line item required",
    )
    notes: str | None = Field(
        None,
        max_length=5000,
        description="Vendor-facing or internal notes",
    )
    terms_and_conditions: str | None = Field(
        None,
        max_length=MAX_TERMS_AND_CONDITIONS_LENGTH,
        alias="termsAndConditions",
        description="Terms & conditions — max 2000 characters",
    )
    vendor_reference: str | None = Field(
        None,
        max_length=200,
        alias="vendorReference",
        description="The vendor's quote number",
    )
    discount_percentage: Decimal | None = Field(
        None, ge=0, le=100, decimal_places=2, alias="discountPercentage"
    )
    vat_enabled: bool = Field(
        default=False,
        alias="vatEnabled",
        description="Enable PO-level VAT computed on the subtotal",
    )
    vat_rate: Decimal | None = Field(
        None,
        ge=0,
        le=1,
        alias="vatRate",
        description=(
            "VAT rate as a fraction (e.g. 0.16 for 16%). Required when "
            "vatEnabled is true; sourced from the shared tax-rate table."
        ),
    )
    vat_compliance_ref: str | None = Field(
        None,
        max_length=255,
        alias="vatComplianceRef",
        description=(
            "VAT/compliance reference printed on the VAT line. Defaults from "
            "the owner profile's tax_pin when omitted; editable per PO."
        ),
    )

    @field_validator(
        "notes",
        "terms_and_conditions",
        "vat_compliance_ref",
        "vendor_reference",
        mode="before",
    )
    @classmethod
    def empty_str_to_none(cls, v: str | None) -> str | None:
        return normalize_empty_str(v)

    @model_validator(mode="after")
    def validate_delivery_date(self) -> "PurchaseOrderCreate":
        """delivery_date, when supplied, must be on or after order_date."""
        if self.delivery_date is not None and self.delivery_date < self.order_date:
            raise ValueError("delivery_date must be on or after order_date")
        return self

    @model_validator(mode="after")
    def validate_vat(self) -> "PurchaseOrderCreate":
        """A VAT rate is required when VAT is enabled."""
        if self.vat_enabled and self.vat_rate is None:
            raise ValueError("vat_rate is required when vat_enabled is true")
        return self

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "vendorId": "123e4567-e89b-12d3-a456-426614174000",
                "orderDate": "2026-06-16",
                "deliveryDate": "2026-06-30",
                "lineItems": [
                    {
                        "itemName": "Steel bolts M8",
                        "description": "Box of 500 grade-8.8 bolts",
                        "quantity": 10,
                        "unitPrice": 1200.00,
                        "taxType": "vat_16",
                    }
                ],
                "notes": "Deliver to the Upper Hill warehouse.",
                "termsAndConditions": "Net 30. Goods remain returnable for 14 days.",
            }
        },
    }


class PurchaseOrderUpdate(BaseModel):
    """Payload for updating an existing purchase order.

    PATCH semantics via model_dump(exclude_unset=True) in the service —
    identical to ExpenseUpdate / QuoteUpdate.

    Editable while draft or pending. Currency and compliance reference follow
    the vendor, so a new vendor brings their own.
    """

    vendor_id: UUID | None = Field(None, alias="vendorId")
    order_date: date | None = Field(None, alias="orderDate")
    delivery_date: date | None = Field(None, alias="deliveryDate")
    line_items: list[PurchaseOrderLineItemCreate] | None = Field(
        None,
        min_length=1,
        alias="lineItems",
    )
    notes: str | None = Field(None, max_length=5000)
    terms_and_conditions: str | None = Field(
        None,
        max_length=MAX_TERMS_AND_CONDITIONS_LENGTH,
        alias="termsAndConditions",
    )
    vendor_reference: str | None = Field(
        None,
        max_length=200,
        alias="vendorReference",
        description="The vendor's quote number",
    )
    discount_percentage: Decimal | None = Field(
        None, ge=0, le=100, decimal_places=2, alias="discountPercentage"
    )
    vat_enabled: bool | None = Field(None, alias="vatEnabled")
    vat_rate: Decimal | None = Field(None, ge=0, le=1, alias="vatRate")
    vat_compliance_ref: str | None = Field(
        None,
        max_length=255,
        alias="vatComplianceRef",
    )

    @field_validator(
        "notes",
        "terms_and_conditions",
        "vat_compliance_ref",
        "vendor_reference",
        mode="before",
    )
    @classmethod
    def empty_str_to_none(cls, v: str | None) -> str | None:
        return normalize_empty_str(v)

    @model_validator(mode="after")
    def validate_delivery_date(self) -> "PurchaseOrderUpdate":
        """Validate date ordering only when both dates are explicitly supplied.

        The mixed case (one date in the payload, one from the DB) is guarded
        in the service against the persisted values.
        """
        if (
            self.delivery_date is not None
            and self.order_date is not None
            and self.delivery_date < self.order_date
        ):
            raise ValueError("delivery_date must be on or after order_date")
        return self

    model_config = {"populate_by_name": True}


# RESPONSE SCHEMAS


class PurchaseOrderReceiptLineResponse(BaseModel):
    """How much of one line a delivery brought."""

    po_line_id: UUID
    quantity: Decimal

    model_config = {"from_attributes": True}


class PurchaseOrderReceiptResponse(BaseModel):
    """One delivery against the order."""

    id: UUID
    received_on: date
    recorded_by: UUID | None = None
    created_at: datetime
    lines: list[PurchaseOrderReceiptLineResponse]

    model_config = {"from_attributes": True}


class PurchaseOrderExpenseResponse(BaseModel):
    """An expense that bills the order."""

    id: UUID
    expense_reference: str
    expense_date: date
    vendor_reference: str | None = None
    status: str
    total_due: Decimal
    balance_due: Decimal

    model_config = {"from_attributes": True}


class PurchaseOrderResponse(BaseModel):
    """Full purchase-order detail, returned by every endpoint that changes one."""

    id: UUID
    po_number: str
    po_reference: str
    vendor_id: UUID

    order_date: date
    delivery_date: date | None = None
    vendor_reference: str | None = None
    status: str
    currency: str
    is_recurring: bool

    subtotal: Decimal
    discount_percentage: Decimal | None = None
    discount_value: Decimal
    tax_total: Decimal
    total: Decimal

    vat_enabled: bool = False
    vat_rate: Decimal | None = None
    vat_compliance_ref: str | None = None

    compliance_ref: str | None = None
    notes: str | None = None
    terms_and_conditions: str | None = None

    created_at: datetime
    updated_at: datetime
    created_by: UUID | None = None
    submitted_at: datetime | None = None
    submitted_by: UUID | None = None
    approved_at: datetime | None = None
    approved_by: UUID | None = None
    sent_at: datetime | None = None
    canceled_at: datetime | None = None
    version: int

    # Relationships
    vendor: VendorSummary
    line_items: list[PurchaseOrderLineItemResponse] = Field(default_factory=list)
    documents: list[PurchaseOrderDocumentResponse] = Field(default_factory=list)
    receipts: list[PurchaseOrderReceiptResponse] = Field(default_factory=list)
    expenses: list[PurchaseOrderExpenseResponse] = Field(default_factory=list)

    # Derived on the model
    quantity_ordered: Decimal
    quantity_received: Decimal
    billed_total: Decimal
    can_bill: bool
    is_editable: bool
    days_late: int

    model_config = {"from_attributes": True}


# LIST / FILTER SCHEMAS


class PurchaseOrderSummary(BaseModel):
    """Row of the paginated list, from a projection rather than full orders."""

    id: UUID
    po_number: str
    po_reference: str
    vendor_id: UUID
    vendor_name: str  # joined from the vendors table in the list query

    order_date: date
    delivery_date: date | None = None
    vendor_reference: str | None = None
    status: str
    currency: str
    total: Decimal
    billed_total: Decimal
    quantity_ordered: Decimal
    quantity_received: Decimal
    is_recurring: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class PurchaseOrderStatusCounts(BaseModel):
    """Status counts for the filter-tab bar; every order is in ``all``."""

    all: int = 0
    draft: int = 0
    pending: int = 0
    approved: int = 0
    sent: int = 0
    partial: int = 0
    received: int = 0
    canceled: int = 0


class PurchaseOrderFilterParams(BaseModel):
    """Query parameters for filtering the purchase-orders list.

    Single contract shared by the list view and the Excel export so the two
    can never drift. Mirrors ExpenseFilterParams adapted to PO dates
    (order_date / delivery_date).
    """

    status: PurchaseOrderStatus | None = Field(None, description="Filter by status")
    vendor_id: UUID | None = Field(
        None,
        alias="vendorId",
        description="Filter by vendor",
    )
    date_from: date | None = Field(
        None,
        alias="dateFrom",
        description="order_date >= this value",
    )
    date_to: date | None = Field(
        None,
        alias="dateTo",
        description="order_date <= this value",
    )
    delivery_date_from: date | None = Field(
        None,
        alias="deliveryDateFrom",
        description="delivery_date >= this value",
    )
    delivery_date_to: date | None = Field(
        None,
        alias="deliveryDateTo",
        description="delivery_date <= this value",
    )
    search: str | None = Field(
        None,
        max_length=100,
        description="Search number, reference, vendor quote number or vendor",
    )

    model_config = {"populate_by_name": True}


# SEND ACTION SCHEMAS


class PurchaseOrderSendRequest(BaseModel):
    """Payload for sending a purchase order to its vendor by email.

    All fields are optional: ``toEmail`` defaults to the vendor's email
    (resolved server-side), and ``subject`` / ``body`` fall back to the
    service-generated vendor-facing template when omitted.
    """

    to_email: str | None = Field(
        None,
        description="Override recipient email (defaults to the vendor email)",
        alias="toEmail",
    )
    subject: str | None = Field(
        None,
        max_length=200,
        description="Email subject (auto-generated if not provided)",
    )
    body: str | None = Field(
        None,
        max_length=5000,
        description="Email body (uses the template if not provided)",
    )
    attach_pdf: bool = Field(
        default=True,
        description="Whether to attach the purchase-order PDF",
        alias="attachPdf",
    )

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "toEmail": "vendor@example.com",
                "subject": "Purchase Order PO-000042 from Business Central",
                "body": "Please find attached our purchase order.",
                "attachPdf": True,
            }
        },
    }


class PurchaseOrderSendResponse(BaseModel):
    """Response returned after sending a purchase order."""

    purchase_order_id: UUID
    sent_to: str
    sent_at: datetime
    message: str = "Purchase order sent successfully"


# DUPLICATE ACTION SCHEMA


class PurchaseOrderDuplicateResponse(BaseModel):
    """Response returned after duplicating a purchase order.

    Mirrors the Quote duplicate response: returns the original and the new
    DRAFT identifiers plus the new system reference so the frontend can
    redirect straight to the editable copy.
    """

    original_po_id: UUID
    new_po_id: UUID
    new_po_reference: str
    message: str = "Purchase order duplicated successfully"


# CALCULATION PREVIEW


class PurchaseOrderCalculationResponse(BaseModel):
    """Totals preview: ``total = subtotal - discount_value + tax_total``."""

    subtotal: Decimal
    discount_value: Decimal
    tax_total: Decimal
    total: Decimal = Field(validation_alias="total_due")
    line_items: list[dict] = Field(
        default_factory=list,
        description="Line items with calculated totals",
    )


# RECEIVING


class PurchaseOrderReceiveLine(BaseModel):
    """How much of one order line arrived."""

    line_id: UUID = Field(..., alias="lineId")
    quantity: Decimal = Field(..., ge=0, decimal_places=2)

    model_config = {"populate_by_name": True}


class PurchaseOrderReceive(BaseModel):
    """One delivery; lines left out or at zero did not arrive."""

    received_on: date = Field(
        default_factory=reporting_date,
        alias="receivedOn",
        description="Between the order date and today",
    )
    lines: list[PurchaseOrderReceiveLine] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_lines(self) -> "PurchaseOrderReceive":
        if len({line.line_id for line in self.lines}) != len(self.lines):
            raise ValueError("each item can only be listed once")
        return self

    model_config = {"populate_by_name": True}


# BILLING


class PurchaseOrderBill(BaseModel):
    """Bill everything on the order that can be billed now, as an expense."""

    bill_date: date = Field(default_factory=reporting_date, alias="billDate")
    due_date: date | None = Field(
        None,
        alias="dueDate",
        description="On or after the bill date; defaults to the vendor's terms",
    )
    category: PurchaseCategory | None = Field(
        None, description="Defaults to the vendor's category"
    )
    vendor_reference: str | None = Field(
        None,
        max_length=100,
        alias="vendorReference",
        description="The vendor's own invoice number",
    )

    @field_validator("vendor_reference", mode="before")
    @classmethod
    def empty_str_to_none(cls, v: str | None) -> str | None:
        return normalize_empty_str(v)

    @model_validator(mode="after")
    def validate_due_date(self) -> "PurchaseOrderBill":
        if self.due_date is not None and self.due_date < self.bill_date:
            raise ValueError("due_date must be on or after bill_date")
        return self

    model_config = {"populate_by_name": True}
