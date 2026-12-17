"""
Pydantic schemas for the Expenses API.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import (
    BaseModel,
    Field,
    PrivateAttr,
    computed_field,
    field_validator,
    model_validator,
)

from app.common.currencies import CurrencyCode
from app.common.document_filters import DocumentFilterParams
from app.common.exchange_rate import ExchangeRate
from app.common.reporting_time import (
    calculate_days_overdue,
    reporting_date,
)
from app.common.validators import empty_str_to_none as normalize_empty_str
from app.common.voiding import PaymentState, VoidDetails
from app.constants.enums import (
    Currency,
    ExpenseStatus,
    PaymentMethod,
    PurchaseCategory,
    TaxType,
)

# VENDOR SUMMARY


class VendorSummary(BaseModel):
    """
    Vendor fields surfaced on expense responses
    """

    id: UUID
    vendor_name: str
    email: str | None = None
    phone_primary: str | None = None
    phone_secondary: str | None = None

    model_config = {"from_attributes": True}


# LINE ITEM SCHEMAS


class ExpenseLineItemCreate(BaseModel):
    """Payload for a single line item — used on create and full line-item replace."""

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
        default=TaxType.VAT_16,
        alias="taxType",
        description="Tax type applied to this line item",
    )

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "itemName": "Office Supplies",
                "description": "Printer cartridges and A4 paper reams",
                "quantity": 5,
                "unitPrice": 2500.00,
                "taxType": "vat_16",
            }
        },
    }


class ExpenseLineItemResponse(BaseModel):
    """Line item in API responses — mirrors InvoiceLineItemResponse."""

    id: UUID
    line_number: int
    item_name: str
    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal
    tax_type: str
    tax_amount: Decimal
    po_line_id: UUID | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# DOCUMENT SCHEMAS


class ExpenseDocumentResponse(BaseModel):
    """
    Document attachment in API responses.

    storage_key is intentionally excluded — it is an internal detail
    that must never be sent to clients.
    """

    id: UUID
    expense_id: UUID
    filename: str
    file_size_bytes: int
    file_size_kb: float  # @property on model — readable via from_attributes
    mime_type: str
    source: str
    document_type: str
    payment_id: UUID | None = None
    uploaded_at: datetime
    uploaded_by: UUID | None = None

    model_config = {"from_attributes": True}


# PAYMENT SCHEMAS


class ExpensePaymentCreate(BaseModel):
    """
    Payload for recording a payment
    """

    amount: Decimal = Field(
        ...,
        gt=0,
        decimal_places=2,
        description=(
            "Payment amount — must be > 0. May exceed the current balance_due "
            "(overpayment is recorded and drives balance_due negative)."
        ),
    )
    payment_date: date = Field(
        ...,
        alias="paymentDate",
        description="Date the payment was made — required",
    )
    payment_method: PaymentMethod = Field(
        default=PaymentMethod.OTHER,
        alias="paymentMethod",
        description="How it was paid. A reference is required unless cash.",
    )
    reference: str | None = Field(
        None,
        max_length=200,
        description="Transaction ID, cheque number, or remittance reference",
    )
    notes: str | None = Field(
        None,
        max_length=2000,
        description="Internal notes for this payment entry",
    )

    @field_validator("reference", "notes", mode="before")
    @classmethod
    def empty_str_to_none(cls, v: str | None) -> str | None:
        return normalize_empty_str(v)

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "amount": 5000.00,
                "paymentDate": "2026-05-20",
                "reference": "TXN-9981234",
                "notes": "Paid via M-Pesa",
            }
        },
    }


class ExpenseAlreadyPaid(BaseModel):
    """How an expense entered as already paid was paid, in full, on its date."""

    payment_method: PaymentMethod = Field(..., alias="paymentMethod")
    reference: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=2000)

    @field_validator("reference", "notes", mode="before")
    @classmethod
    def empty_str_to_none(cls, v: str | None) -> str | None:
        return normalize_empty_str(v)

    model_config = {"populate_by_name": True}


class ExpensePaymentResponse(VoidDetails, BaseModel):
    """Payment record in API responses."""

    id: UUID
    expense_id: UUID
    payment_number: str
    amount: Decimal
    payment_date: date
    payment_method: str
    reference: str | None = None
    notes: str | None = None
    document_id: UUID | None = None
    invoice_number: str | None = None
    original_amount: Decimal | None = None
    original_currency: str | None = None
    exchange_rate: Decimal | None = None
    created_at: datetime
    recorded_by: UUID | None = None

    model_config = {"from_attributes": True}


class VendorPayment(ExpensePaymentResponse):
    """A payment in a list, with the expense it settled and who was paid."""

    expense_reference: str
    vendor_reference: str | None = None
    currency: str
    vendor_id: UUID
    vendor_name: str


class VendorPaymentFilterParams(BaseModel):
    """What the vendor payments can be narrowed by."""

    state: PaymentState = PaymentState.RECORDED
    vendor_id: UUID | None = None
    currency: CurrencyCode | None = None
    method: PaymentMethod | None = None
    date_from: date | None = None
    date_to: date | None = None
    search: str | None = None


# EXPENSE REQUEST SCHEMAS


class ExpenseCreate(BaseModel):
    """Payload for creating a new expense record ."""

    vendor_id: UUID = Field(
        ...,
        alias="vendorId",
        description="Vendor this expense is payable to — required ",
    )
    expense_date: date = Field(
        default_factory=reporting_date,
        alias="expenseDate",
        description="Date the expense was incurred",
    )
    due_date: date | None = Field(
        None,
        alias="dueDate",
        description="On or after expense_date; defaults to the vendor's terms",
    )
    currency: CurrencyCode = Field(
        default=Currency.KES,
        description="ISO 4217 currency code — locked after first save",
    )
    is_recurring: bool = Field(
        default=False,
        alias="isRecurring",
        description="Recurring-bill flag — informational only in v1",
    )
    line_items: list[ExpenseLineItemCreate] = Field(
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

    category: PurchaseCategory | None = Field(
        None, description="Defaults to the vendor's category"
    )
    description: str | None = Field(None, max_length=600)
    vendor_reference: str | None = Field(
        None,
        max_length=100,
        alias="vendorReference",
        description="The vendor's own invoice number",
    )
    discount_percentage: Decimal | None = Field(
        None, ge=0, le=100, decimal_places=2, alias="discountPercentage"
    )
    vat_enabled: bool = Field(False, alias="vatEnabled")
    vat_rate: Decimal | None = Field(None, ge=0, le=1, alias="vatRate")
    exchange_rate: ExchangeRate | None = Field(
        None,
        alias="exchangeRate",
        description=(
            "Shillings per unit of a foreign document currency, for the VAT "
            "report. Left out, the organisation's rate is used as an estimate."
        ),
    )

    payment: ExpenseAlreadyPaid | None = Field(
        None, description="Send when the whole expense is already paid"
    )

    @field_validator("notes", "description", "vendor_reference", mode="before")
    @classmethod
    def empty_str_to_none(cls, v: str | None) -> str | None:
        return normalize_empty_str(v)

    @model_validator(mode="after")
    def validate_due_date(self) -> "ExpenseCreate":
        """due_date must be on or after expense_date."""
        if self.due_date is not None and self.due_date < self.expense_date:
            raise ValueError("due_date must be on or after expense_date")
        return self

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "vendorId": "123e4567-e89b-12d3-a456-426614174000",
                "expenseDate": "2026-05-19",
                "dueDate": "2026-06-19",
                "currency": "KES",
                "isRecurring": False,
                "lineItems": [
                    {
                        "itemName": "Office Rent — May 2026",
                        "description": "Monthly office space Upper Hill",
                        "quantity": 1,
                        "unitPrice": 85000.00,
                        "taxType": "vat_16",
                    }
                ],
                "notes": "Please remit to Equity Bank Ac 1234567890.",
            }
        },
    }


class ExpenseUpdate(BaseModel):
    """
    Payload for updating an existing expense.

    PATCH semantics via model_dump(exclude_unset=True) in the service —
    identical to QuoteUpdate / InvoiceUpdate pattern.

    Currency is left out on purpose: it follows the vendor. An expense is
    editable until it is paid in full or cancelled.
    """

    vendor_id: UUID | None = Field(None, alias="vendorId")
    expense_date: date | None = Field(None, alias="expenseDate")
    due_date: date | None = Field(None, alias="dueDate")
    is_recurring: bool | None = Field(None, alias="isRecurring")
    line_items: list[ExpenseLineItemCreate] | None = Field(
        None,
        min_length=1,
        alias="lineItems",
    )
    notes: str | None = Field(None, max_length=5000)

    category: PurchaseCategory | None = Field(None)
    description: str | None = Field(None, max_length=600)
    vendor_reference: str | None = Field(
        None,
        max_length=100,
        alias="vendorReference",
        description="The vendor's own invoice number",
    )
    discount_percentage: Decimal | None = Field(
        None, ge=0, le=100, decimal_places=2, alias="discountPercentage"
    )
    vat_enabled: bool | None = Field(None, alias="vatEnabled")
    vat_rate: Decimal | None = Field(None, ge=0, le=1, alias="vatRate")

    @field_validator("notes", "description", "vendor_reference", mode="before")
    @classmethod
    def empty_str_to_none(cls, v: str | None) -> str | None:
        return normalize_empty_str(v)

    @model_validator(mode="after")
    def validate_due_date(self) -> "ExpenseUpdate":
        """
        Validate date ordering only when both dates are explicitly supplied.
        Mirrors QuoteUpdate.validate_due_date behaviour.
        """
        if (
            self.due_date is not None
            and self.expense_date is not None
            and self.due_date < self.expense_date
        ):
            raise ValueError("due_date must be on or after expense_date")
        return self

    model_config = {"populate_by_name": True}


class MarkAsPaidRequest(BaseModel):
    """
    Optional body for the Mark-as-Paid action.

    paid_at defaults to now() in the service when not provided.
    Records one vendor payment for everything still owed.
    """

    paid_at: datetime | None = Field(
        None,
        alias="paidAt",
        description="Override the paid timestamp (defaults to server now)",
    )

    model_config = {"populate_by_name": True}


# RESPONSE SCHEMAS


class ExpenseResponse(BaseModel):
    """
    Full expense detail — returned by create, update, get-by-id, and actions.
    Mirrors InvoiceResponse structure adapted to the Expense domain.
    """

    id: UUID
    expense_number: str
    expense_reference: str
    vendor_id: UUID

    expense_date: date
    due_date: date
    category: str
    description: str
    vendor_reference: str | None = None
    purchase_order_id: UUID | None = None
    po_reference: str | None = None
    status: str
    currency: str
    is_recurring: bool

    subtotal: Decimal
    discount_percentage: Decimal | None = None
    discount_value: Decimal
    vat_enabled: bool
    vat_rate: Decimal | None = None
    exchange_rate: Decimal | None = None
    tax_total: Decimal
    total_due: Decimal
    amount_paid: Decimal
    balance_due: Decimal

    notes: str | None = None

    created_at: datetime
    updated_at: datetime
    paid_at: datetime | None = None
    canceled_at: datetime | None = None
    created_by: UUID | None = None
    version: int

    # Relationships
    vendor: VendorSummary
    line_items: list[ExpenseLineItemResponse] = Field(default_factory=list)
    payments: list[ExpensePaymentResponse] = Field(default_factory=list)
    voided_payments: list[ExpensePaymentResponse] = Field(
        default_factory=list,
        description="Payments recorded by mistake. They count nowhere",
    )
    documents: list[ExpenseDocumentResponse] = Field(default_factory=list)

    # Derived on the model
    is_editable: bool
    is_overdue: bool
    days_overdue: int

    model_config = {"from_attributes": True}


class ExpenseSummary(BaseModel):
    """
    Lightweight row for the paginated list view.
    Built from a projection query — no ORM model instance.
    """

    id: UUID
    expense_number: str
    expense_reference: str
    vendor_id: UUID
    vendor_name: str  # joined from vendors table in list query

    expense_date: date
    due_date: date
    category: str
    description: str
    vendor_reference: str | None = None
    purchase_order_id: UUID | None = None
    po_reference: str | None = None
    status: str
    currency: str
    total_due: Decimal
    balance_due: Decimal
    is_recurring: bool
    created_at: datetime

    _as_of_date: date = PrivateAttr(default_factory=reporting_date)

    def set_as_of(self, as_of: date | None) -> None:
        """Count days overdue from ``as_of`` instead of today."""
        if as_of is not None:
            self._as_of_date = as_of

    @computed_field
    @property
    def is_overdue(self) -> bool:
        return self.status == ExpenseStatus.OVERDUE

    @computed_field
    @property
    def days_overdue(self) -> int:
        if not self.is_overdue:
            return 0
        return calculate_days_overdue(
            self.status, self.due_date, as_of_date=self._as_of_date
        )

    model_config = {"from_attributes": True}


class ExpenseStatusCounts(BaseModel):
    """
    Status counts for the filter-tab bar.
    Mirrors QuoteStatusCounts / InvoiceStatusCounts pattern.
    """

    all: int = 0
    pending: int = 0
    partial: int = 0
    paid: int = 0
    overdue: int = 0
    canceled: int = 0  # left out of `all`


class ExpenseTotals(BaseModel):
    """What is owed in one currency. Currencies are never added together."""

    currency: str
    outstanding: Decimal = Field(description="Owed to vendors")
    outstanding_count: int
    overdue: Decimal = Field(description="The part of it that is past due")
    overdue_count: int
    credit: Decimal = Field(description="Paid above what expenses came to")


class ExpenseSpending(BaseModel):
    """What was spent in one currency. Currencies are never added together."""

    currency: str
    total: Decimal = Field(description="Including VAT")
    net: Decimal = Field(
        description="After discounts, excluding VAT: what the income statement counts"
    )
    paid: Decimal
    count: int


class ExpenseStatisticsResponse(BaseModel):
    """Aggregated statistics for dashboard display."""

    total_expenses: int
    total_amount: Decimal  # matches get_statistics() dict key exactly
    total_paid: Decimal
    total_outstanding: Decimal
    overdue_count: int
    overdue_amount: Decimal
    average_expense_value: Decimal
    average_days_to_payment: float
    date_from: date | None = None
    date_to: date | None = None

    model_config = {"from_attributes": True}


# FILTER SCHEMA


class ExpenseFilterParams(DocumentFilterParams[ExpenseStatus]):
    """
    Query parameters for filtering the expenses list.
    Mirrors InvoiceFilterParams / QuoteFilterParams pattern.
    """

    vendor_id: UUID | None = Field(
        None,
        alias="vendorId",
        description="Filter by vendor",
    )
    category: PurchaseCategory | None = None
    purchase_order_id: UUID | None = Field(None, alias="purchaseOrderId")
    as_of: date | None = Field(
        None, alias="asOf", description="Work out status and balance on this date"
    )
    date_from: date | None = Field(
        None,
        alias="dateFrom",
        description="expense_date >= this value",
    )
    date_to: date | None = Field(
        None,
        alias="dateTo",
        description="expense_date <= this value",
    )
    due_date_from: date | None = Field(
        None,
        alias="dueDateFrom",
        description="due_date >= this value",
    )
    due_date_to: date | None = Field(
        None,
        alias="dueDateTo",
        description="due_date <= this value",
    )
    is_recurring: bool | None = Field(
        None,
        alias="isRecurring",
        description="Filter by recurring flag",
    )
    search: str | None = Field(
        None,
        max_length=100,
        description="Search expense_number, expense_reference, or vendor name",
    )


# CALCULATION PREVIEW


class ExpenseCalculationResponse(BaseModel):
    """
    Totals preview — POST /expenses/calculate.

    total_due = subtotal - discount + tax_total.
    Mirrors QuoteCalculationResponse / InvoiceCalculationResponse.
    """

    subtotal: Decimal
    discount_value: Decimal
    tax_total: Decimal
    total_due: Decimal
    line_items: list[dict] = Field(
        default_factory=list,
        description="Line items with calculated totals",
    )
