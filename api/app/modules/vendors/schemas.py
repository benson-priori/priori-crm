"""
Pydantic schemas for the Vendors module API.
"""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    computed_field,
    field_validator,
)

from app.common.currencies import CurrencyCode
from app.common.reporting_time import reporting_date
from app.common.validators import (
    empty_str_to_none as _empty_str_to_none,
)
from app.constants.enums import Currency, PurchaseCategory, VendorStatus
from app.modules.customers.schemas import StatementAgeing

# Helpers

_URL_SCHEME_RE = re.compile(r"^https?://", re.IGNORECASE)


def _normalise_website(v: str | None) -> str | None:
    """
    Add https:// prefix when no scheme is present.
    Returns None for blank / None values.
    Mirrors the ORM-layer validator so the schema can return the normalised
    value in validation errors before it ever reaches the DB.
    """
    if v is None:
        return None
    stripped = v.strip()
    if not stripped:
        return None
    if not _URL_SCHEME_RE.match(stripped):
        return f"https://{stripped}"
    return stripped


class VendorBase(BaseModel):
    """
    Schema for creating a new vendor.

    Covers 2 modal paths:
        Path A (new from scratch): all fields filled manually.
        Path B (from existing contact): same fields, pre-populated from contact;
            contact_id is set so the service can record the linkage.

    Only vendor_name is required
    """

    vendor_name: str = Field(..., min_length=1, max_length=255, alias="vendorName")
    address: str | None = Field(None, max_length=5000)
    email: EmailStr | None = Field(None, max_length=320)
    city: str | None = Field(None, max_length=100)
    country: str | None = Field(None, max_length=100)
    phone_primary: str | None = Field(None, max_length=50, alias="phonePrimary")
    phone_secondary: str | None = Field(None, max_length=50, alias="phoneSecondary")
    website: str | None = Field(None, max_length=500)
    vat_number: str | None = Field(None, max_length=100, alias="vatNumber")
    tax_id_pin: str | None = Field(None, max_length=100, alias="taxIdPin")
    currency: CurrencyCode | None = Field(default=Currency.KES)
    notes: str | None = Field(None, max_length=5000, alias="notes")
    category: PurchaseCategory | None = Field(
        None, description="Default category of purchases from this vendor"
    )
    payment_terms_days: int | None = Field(
        None,
        ge=0,
        le=365,
        alias="paymentTermsDays",
        description="Days a bill is due in; blank follows the organisation's setting",
    )

    # Set only when vendor is created from an existing contact
    contact_id: UUID | None = Field(None, alias="contactId")

    # Field Validators

    @field_validator(
        "vendor_name",
        "address",
        "city",
        "country",
        "phone_primary",
        "phone_secondary",
        "vat_number",
        "tax_id_pin",
        "notes",
        mode="before",
    )
    @classmethod
    def coerce_blank_to_none_or_strip(cls, v: str | None) -> str | None:
        return _empty_str_to_none(v)

    @field_validator("email", mode="before")
    @classmethod
    def normalise_email(cls, v: str | None) -> str | None:
        cleaned = _empty_str_to_none(v)
        return cleaned.lower() if cleaned else None

    @field_validator("website", mode="before")
    @classmethod
    def normalise_website(cls, v: str | None) -> str | None:
        """Normalise URL: strip, add https:// if no scheme present."""
        return _normalise_website(v)

    @field_validator("vendor_name", mode="after")
    @classmethod
    def vendor_name_not_blank(cls, v: str | None) -> str:
        """After stripping, vendor name must not be empty."""
        if not v or not v.strip():
            raise ValueError("Please enter a vendor name.")
        return v

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "vendorName": "Acme Virtual Studio Ltd",
                "address": "Watermark Business Park, Nairobi",
                "email": "accounts@example.com",
                "country": "Kenya",
                "phonePrimary": "+254700000000",
                "phoneSecondary": None,
                "website": "www.example.com",
                "currency": "KES",
                "vatNumber": "V0012345X",
                "taxIdPin": "P09GIDHWOKD",
                "notes": None,
                "contactId": None,
            }
        },
    }


class VendorCreate(VendorBase):
    """Schema for creating a vendor from scratch or from an existing contact."""

    vendor_name: str = Field(..., min_length=1, max_length=255, alias="vendorName")
    contact_id: UUID | None = Field(None, alias="contactId")

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "vendorName": "Acme Virtual Studio Ltd",
                "address": "Watermark",
                "email": "finance@example.com",
                "country": "Kenya",
                "phonePrimary": "+254 700 000 000",
                "phoneSecondary": "+254 711 000 000",
                "website": "www.example.com",
                "vatNumber": "VAT-001",
                "taxIdPin": "P09GIDHWOKD",
                "currency": "KES",
                "contactId": None,
            }
        },
    }


class VendorUpdate(VendorBase):
    """Schema for editing an existing vendor profile.

    `status` is intentionally NOT editable here: lifecycle changes must
    go through the dedicated activate/deactivate endpoints so the
    `_transition()` state machine and version bump are enforced. Allowing a
    plain PUT to set status would bypass ALLOWED_TRANSITIONS.

    All fields are optional: an update accepts a partial payload and only the
    provided fields are applied (the service uses exclude_unset).
    """

    vendor_name: str | None = Field(
        None, min_length=1, max_length=255, alias="vendorName"
    )
    contact_id: UUID | None = Field(None, alias="contactId")

    model_config = {"populate_by_name": True}


# Vendor Response Schemas


class VendorBalance(BaseModel):
    """What is owed to a vendor in one currency. Never added to another."""

    currency: str
    unpaid: Decimal
    overdue: Decimal = Field(description="The part of it that is past due")


class VendorResponse(BaseModel):
    """
    Complete vendor responses
    """

    id: UUID
    vendor_code: str | None = None
    vendor_name: str
    category: str
    payment_terms_days: int | None = None
    address: str | None = None
    email: str | None = None
    city: str | None = None
    country: str | None = None
    phone_primary: str | None = None
    phone_secondary: str | None = None
    website: str | None = None
    currency: str
    vat_number: str | None = None
    tax_id_pin: str | None = None
    notes: str | None = None
    status: str
    contact_id: UUID | None = None

    created_at: datetime
    updated_at: datetime
    created_by: UUID | None = None
    version: int

    # Injected by service layer
    vendor_since_year: int = Field(
        ...,
        description="Year extracted from created_at",
    )
    display_initials: str = Field(
        ...,
        description="Two-letter avatar initials derived from vendor_name",
    )
    payables: Decimal = Field(
        default=Decimal("0.00"),
        description=(
            "Still owed on the vendor's expenses in their own currency. "
            "Purchase orders never count."
        ),
    )
    total_unpaid: Decimal = Field(
        default=Decimal("0.00"),
        description="Same as payables.",
    )
    overdue_total: Decimal = Field(
        default=Decimal("0.00"),
        description="The part of it that is past due.",
    )
    balances: list[VendorBalance] = Field(
        default_factory=list,
        description="What is owed in each currency, the vendor's own first",
    )
    statement_currencies: list[str] = Field(
        default_factory=list,
        description="Currencies the vendor has an account in, their own first",
    )

    model_config = {"from_attributes": True}


class VendorSummary(BaseModel):
    """
    Lightweight vendor row for the list view data table.

    Excludes verbose contact fields to keep list payloads small.
    The `payables` aggregate is included because it is a visible column.
    """

    id: UUID
    vendor_code: str | None = None
    vendor_name: str
    category: str
    email: str | None = None
    phone_primary: str | None = None
    status: str
    currency: str

    # Computed aggregate — injected by service
    payables: Decimal = Field(
        default=Decimal("0.00"), description="Owed in the vendor's own currency"
    )
    balances: list[VendorBalance] = Field(
        default_factory=list,
        description="What is owed in each currency, the vendor's own first",
    )

    created_at: datetime

    @computed_field
    @property
    def is_active(self) -> bool:
        """Convenience predicate used by the frontend Actions dropdown."""
        return self.status == VendorStatus.ACTIVE

    model_config = {"from_attributes": True}


class VendorStatusCounts(BaseModel):
    """Counts for the tabs. Owing and overdue vendors have a status too."""

    all: int = 0
    active: int = 0
    inactive: int = 0
    owing: int = 0
    overdue: int = 0


# Payable statuses (expenses/bills) plus the purchase-order lifecycle
# statuses. POs are non-payable commitments, so their statuses live in the
# same union only so the shared transaction-list row can represent them —
# the days_overdue/status_display computed fields stay payable-only.
TransactionStatus = Literal[
    "paid",
    "pending",
    "partial",
    "overdue",
    "draft",
    "approved",
    "sent",
    "received",
    "canceled",
]
TransactionType = Literal["expense", "bill", "purchase_order"]

# Payable statuses that drive the overdue countdown; PO statuses are excluded.
_PAYABLE_OVERDUE_STATUS = "overdue"


class VendorTransactionSummary(BaseModel):
    """
    A single row in the vendor detail transaction list.

    NOTE: FastAPI serializes response models by alias, and the frontend reads
    snake_case keys (transaction_type, ref_no, due_date) - so those fields
    must NOT carry camelCase aliases (#33). transaction_date keeps the "date"
    alias because the frontend reads `item.date`.
    """

    id: UUID = Field(description="Expense or Bill UUID")
    transaction_type: TransactionType = Field(description="Source record type")
    ref_no: str = Field(description="Reference number, e.g. INV-202407")
    transaction_date: date = Field(description="Transaction date", alias="date")
    amount: Decimal = Field(description="Total transaction amount")
    balance: Decimal = Field(description="Outstanding balance on the transaction")
    status: TransactionStatus = Field(description="Payment status")
    due_date: date | None = Field(None, description="Due date")

    @computed_field
    @property
    def days_overdue(self) -> int:
        """
        Days past due for overdue transactions.
        """
        if self.status != "overdue" or self.due_date is None:
            return 0
        delta = (reporting_date() - self.due_date).days  # `date` is the type again
        return max(delta, 0)

    @computed_field
    @property
    def status_display(self) -> str:
        """
        Status label: 'Paid' | 'Pending' | 'Overdue (N days)'
        """
        if self.status == "overdue" and self.days_overdue > 0:
            return f"Overdue ({self.days_overdue} days)"
        return self.status.capitalize()

    model_config = {"populate_by_name": True, "from_attributes": True}


# Vendor Detail Card Schemas (Total POs / Total Payments / Total Bills)

# Each detail card renders a total plus a list of the underlying transactions.
# A bill is paid or pending, a payment is always paid, and a purchase order,
# which takes no payments, is billed in full or not.
CardPaymentState = Literal["paid", "pending", "billed", "not_billed"]

# Source tag on a card row — lets the frontend route a row to its document.
CardItemSource = Literal[
    "purchase_order",
    "bill",
    "expense_payment",
]


class VendorCardItem(BaseModel):
    """A single transaction row inside a vendor detail card."""

    id: UUID = Field(description="Source document (or payment) UUID")
    source: CardItemSource = Field(description="Row source type")
    ref_no: str = Field(description="Reference number, e.g. PO-0042 / EXP-0042")
    transaction_date: date = Field(description="Row date", alias="date")
    amount: Decimal = Field(description="Row amount (document total or payment)")
    payment_state: CardPaymentState = Field(
        description="Bills: paid | pending. Payments: paid. POs: billed | not_billed"
    )

    # Payment-only columns (null on PO/bill rows). payment_ref is the payment's
    # own reference; parent_id is the expense, so the row can link back to it.
    invoice_number: str | None = Field(
        None, description="The vendor's invoice number the payment is for"
    )
    payment_ref: str | None = Field(
        None, description="Payment reference (cheque / transaction id)"
    )
    parent_id: UUID | None = Field(None, description="The expense a payment row is for")

    model_config = {"populate_by_name": True, "from_attributes": True}


class VendorCardSummary(BaseModel):
    """A vendor detail card: aggregate totals + a paginated, tagged row list.

    Backs the three cards on the vendor detail Overview tab (Total POs,
    Total Payments, Total Bills/Invoices). Aggregates are computed fresh in
    SQL over the whole date-filtered set (never cached, never row-by-row in
    Python); `items` is only the current page.
    """

    total: Decimal = Field(
        default=Decimal("0.00"), description="Sum of document totals in range"
    )
    paid_total: Decimal = Field(
        default=Decimal("0.00"),
        description="Paid so far; on the PO card, billed so far",
    )
    pending_total: Decimal = Field(
        default=Decimal("0.00"),
        description="Still owed; on the PO card, not yet billed",
    )
    count: int = Field(default=0, description="Number of rows in the whole set")
    currency: str = Field(default="KES", description="Display currency (from vendor)")

    period_start: date | None = Field(None, description="Applied filter start")
    period_end: date | None = Field(None, description="Applied filter end")

    # Pagination of `items`
    page: int = Field(default=1)
    per_page: int = Field(default=10)
    total_pages: int = Field(default=1)

    items: list[VendorCardItem] = Field(default_factory=list)


class VendorPayablesSummary(BaseModel):
    """
    Payables summary .
    """

    total_unpaid: Decimal = Field(
        default=Decimal("0.00"), description="Still owed on the vendor's expenses"
    )
    overdue_total: Decimal = Field(
        default=Decimal("0.00"), description="Sum of overdue balances only"
    )
    currency: str = Field(
        default="KES", description="Currency for display (inherited from vendor record)"
    )


# Statement Schemas

VendorStatementSourceType = Literal[
    "opening_balance",
    "expense",
    "expense_payment",
]


class VendorStatementTransaction(BaseModel):
    """Single transaction line in a vendor statement."""

    transaction_date: date = Field(description="Date of the transaction", alias="date")
    description: str = Field(description="Human-readable description of the line")
    source_type: VendorStatementSourceType = Field(description="Type of source")
    source_id: UUID | None = Field(
        default=None, description="UUID of the source record for this ledger row"
    )
    reference: str | None = Field(default=None, description="EXP- or VP- number")
    detail: str | None = Field(
        default=None, description="Detailed description of the transaction"
    )
    amount: Decimal = Field(
        description="Amount charged (expense/bill). 0.00 for payments."
    )
    payment: Decimal = Field(description="Amount paid. 0.00 for expense/bill lines.")
    balance: Decimal = Field(description="Running balance after this line")
    expense_id: UUID | None = Field(
        default=None, description="The expense, or the one a payment is for"
    )
    expense_reference: str | None = None

    model_config = {"populate_by_name": True, "from_attributes": True}


class VendorStatementSummary(BaseModel):
    """Account summary for the vendor statement header."""

    opening_balance: Decimal = Field(
        default=Decimal("0.00"), description="Balance carried forward before the period"
    )
    invoiced_amount: Decimal = Field(
        default=Decimal("0.00"), description="Total expenses/bills raised in the period"
    )
    amount_paid: Decimal = Field(
        default=Decimal("0.00"), description="Total payments made in the period"
    )
    balance_due: Decimal = Field(
        default=Decimal("0.00"), description="Closing balance owed at period end"
    )


class OutstandingExpense(BaseModel):
    """An expense still owing on the statement's last day."""

    expense_id: UUID
    expense_reference: str
    vendor_reference: str | None = Field(
        default=None, description="The vendor's own invoice number"
    )
    expense_date: date
    due_date: date
    total: Decimal
    paid: Decimal = Field(description="Paid by the statement's last day")
    balance: Decimal
    days_overdue: int = Field(description="0 when not yet due")


class VendorStatement(BaseModel):
    """Complete vendor statement of account, in one currency."""

    statement_number: str = Field(
        description="Computed, e.g. VST-0001-20261202. Ends with the currency "
        "when that is not the vendor's own"
    )
    vendor: "VendorResponse"
    currency: str = Field(description="The vendor's own unless another was asked for")
    period_start: date
    period_end: date
    summary: VendorStatementSummary
    transactions: list[VendorStatementTransaction]
    outstanding_expenses: list[OutstandingExpense] = Field(
        description="Expenses with a balance on the last day, oldest due first"
    )
    outstanding_total: Decimal
    vendor_credit: Decimal = Field(
        description="Paid beyond the total of overpaid expenses"
    )
    ageing: StatementAgeing
    overdue_amount: Decimal = Field(
        description="Overdue part of the balance owed, after vendor credit"
    )
    reconciled: bool = Field(
        description="outstanding_total less vendor_credit equals balance_due. "
        "Show a warning when false."
    )
    reconciliation_difference: Decimal
    generated_at: datetime

    model_config = {"from_attributes": True}

    @property
    def other_currency(self) -> str | None:
        """The currency, when it is not the vendor's own."""
        return None if self.currency == self.vendor.currency else self.currency


class VendorFilterParams(BaseModel):
    """Query parameters for the vendor list endpoint."""

    status: VendorStatus | Literal["owing", "overdue"] | None = Field(
        None, description="A status, or the vendors something is owed to"
    )
    category: PurchaseCategory | None = None
    search: str | None = Field(
        None,
        max_length=100,
        description="Search across vendor_name, email, and phone_primary",
    )

    @field_validator("status", mode="before")
    @classmethod
    def normalise_status(cls, v: str | None) -> str | None:
        """Accept 'all' as equivalent to None (no filter)."""
        if v is None or v.strip().lower() == "all":
            return None
        return v.strip().lower()

    model_config = {"populate_by_name": True}


class VendorTransactionFilterParams(BaseModel):
    """
    Filter params for the transaction list on the vendor detail view.
    """

    status: TransactionStatus | None = Field(
        None, description="Filter transactions by status. Omit for all."
    )
    transaction_type: TransactionType | None = Field(
        None, description="Filter transactions by type. Omit for all."
    )

    model_config = {"populate_by_name": True}


# Contact Search Schemas


class ContactSearchResult(BaseModel):
    """A single result in the 'Search Existing Vendor' dropdown"""

    id: UUID
    full_name: str
    email: str | None = None
    phone_primary: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None
    website: str | None = None
    vat_number: str | None = None


class ContactSearchResponse(BaseModel):
    """Wrapper for the contact search results list."""

    results: list[ContactSearchResult]
    total: int


# Action / Operation Response Schemas


class VendorActivateResponse(BaseModel):
    """Response after activating a vendor."""

    vendor_id: UUID
    status: str
    message: str = "Vendor activated successfully"


class VendorDeactivateResponse(BaseModel):
    """Response after deactivating a vendor."""

    vendor_id: UUID
    status: str
    message: str = "Vendor deactivated successfully"


class VendorDeleteResponse(BaseModel):
    """Response after successfully deleting a vendor."""

    vendor_id: UUID
    message: str = "Vendor deleted successfully"


class VendorOperationResponse(BaseModel):
    """
    Generic operation envelope — used for error cases and
    any action that does not return the full vendor object.
    """

    success: bool
    message: str
    vendor_id: UUID | None = None
    errors: list[dict] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


# Duplicate Detection Schema


class VendorDuplicateCheckResponse(BaseModel):
    """
    Response for the duplicate email check
    Returned when an email match is found before saving.
    """

    exists: bool
    vendor: VendorSummary | None = None
    message: str | None = None
