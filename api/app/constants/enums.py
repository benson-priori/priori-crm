"""Application-wide enumerations for type safety."""

from decimal import Decimal
from enum import StrEnum

from app.constants.settings_defaults import DEFAULT_DEAL_STAGE_PROBABILITIES


class _StoredEnum(StrEnum):
    """An enum whose values a database CHECK lists."""

    @classmethod
    def db_check(cls, column: str) -> str:
        """The CHECK condition that limits ``column`` to these."""
        return f"{column} IN ({', '.join(f"'{c.value}'" for c in cls)})"


class UserRole(StrEnum):
    """Authorization roles for application users.

    PLATFORM_OPERATOR is outside the tenant role set — a separate authority
    axis, not a rung above ADMIN (ADR-0011: platform and tenant authority
    are disjoint axes). It is the platform (deployment) operator that grants
    per-owner module entitlements via the /platform API. It is deliberately
    NOT a tenant role — it carries no implicit access to tenant business
    data, is not in PRIVILEGED_ROLES, and must never satisfy a tenant role
    check (do not wire hierarchical/ordered role comparisons off this enum).
    ADMIN can perform any tenant action. MANAGER may perform destructive and
    financial operations (hard-delete, record-payment, approve, convert).
    MEMBER may perform ordinary create/update operations only.
    """

    PLATFORM_OPERATOR = "platform_operator"
    ADMIN = "admin"
    MANAGER = "manager"
    MEMBER = "member"

    @property
    def is_privileged(self) -> bool:
        """Whether this role may perform destructive/financial actions."""
        return self in PRIVILEGED_ROLES


class OwnerStatus(StrEnum):
    """Lifecycle of an organisation (owner profile).

    A suspended organisation keeps its data but nobody can sign in to it or
    use it; only the platform operator (super admin) changes this. A removed
    organisation is one its own admin took away: it keeps its data too, is
    hidden from everyone, and only the platform operator can restore it.
    """

    ACTIVE = "active"
    SUSPENDED = "suspended"
    REMOVED = "removed"


#: Single source of truth for the roles allowed to perform destructive /
#: financial actions (hard-delete, record-payment, approve, convert, settle).
#: Use this (or the require_privileged dependency) instead of repeating the
#: (MANAGER, ADMIN) tuple at every call site.
PRIVILEGED_ROLES: frozenset["UserRole"] = frozenset({UserRole.ADMIN, UserRole.MANAGER})


class ModuleKey(StrEnum):
    """Per-owner feature-toggleable application modules.

    Each key identifies a functional module whose availability can be
    switched on/off per owner profile via ``owner_module_settings``.
    A missing settings row means the module is ENABLED (default-on).

    Members listed in :data:`ESSENTIAL_MODULES` are core infrastructure
    (auth, owner profile, health, dashboard) and can never be disabled —
    their routers carry no module gate and the admin API rejects attempts
    to disable them with a 422.
    """

    # Toggleable business modules
    CUSTOMERS = "customers"
    QUOTES = "quotes"
    INVOICES = "invoices"
    DEALS = "deals"
    NURTURE = "nurture"
    PRODUCTS = "products"
    ONBOARDING = "onboarding"
    VENDORS = "vendors"
    EXPENSES = "expenses"
    PURCHASE_ORDERS = "purchase_orders"
    STATEMENTS = "statements"
    REPORTS = "reports"
    SALES_DESK = "sales_desk"

    # Essential modules — never disableable, no router gate
    AUTH = "auth"
    OWNER = "owner"
    HEALTH = "health"
    DASHBOARD = "dashboard"

    @property
    def is_essential(self) -> bool:
        """Whether this module is core infrastructure that cannot be disabled."""
        return self in ESSENTIAL_MODULES


#: Modules that can never be disabled. Their routers carry no
#: require_module gate and PATCH /owner/modules rejects them with 422.
ESSENTIAL_MODULES: frozenset["ModuleKey"] = frozenset(
    {
        ModuleKey.AUTH,
        ModuleKey.OWNER,
        ModuleKey.HEALTH,
        ModuleKey.DASHBOARD,
    }
)


class CustomerStatus(StrEnum):
    """Customer account status."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    DELETED = "deleted"


class CustomerType(StrEnum):
    """Customer classification type."""

    INDIVIDUAL = "individual"
    BUSINESS = "business"


class Currency(StrEnum):
    """The two currencies every organisation starts with.

    The code names them because VAT is declared in one and list prices are
    kept in the other. An organisation can set up more (Settings >
    Currencies), so a field that holds any currency is a ``CurrencyCode``
    (``app.common.currencies``), not this.
    """

    KES = "KES"  # Kenyan Shilling
    USD = "USD"  # US Dollar


#: VAT is declared to KRA in shillings, whatever currency a document is in.
TAX_CURRENCY = Currency.KES


class Industry(StrEnum):
    """Customer industry classification (ratified design vocabulary).

    The 12 values ratified from the Sales Desk design exports
    (``docs/sales-desk-designs/`` on branch ``sales-desk-designs``; see the
    review on !38 and issue #53): the deal-desk prototype's original list
    with 'Hospitality' renamed to 'Hospitality & tourism' plus
    'Agriculture & export' and 'Insurance'. Must stay identical to the
    IN-list in migration ``d5e6f7a8b9c0``.
    """

    FINANCIAL_SERVICES = "Financial services"
    HEALTHCARE = "Healthcare"
    EDUCATION = "Education"
    LOGISTICS_TRANSPORT = "Logistics & transport"
    HOSPITALITY_TOURISM = "Hospitality & tourism"
    AGRICULTURE_EXPORT = "Agriculture & export"
    INSURANCE = "Insurance"
    MANUFACTURING = "Manufacturing"
    PROFESSIONAL_SERVICES = "Professional services"
    NGO_NON_PROFIT = "NGO / Non-profit"
    RETAIL = "Retail"
    OTHER = "Other"


class TaxTreatment(StrEnum):
    """Tax treatment of a customer billing profile.

    Display values from the deal-desk prototype; each maps 1:1 onto an
    existing document-level :class:`TaxType` so profile settings can drive
    line-item taxation without a second taxonomy.
    """

    VAT_16 = "VAT 16%"
    ZERO_RATED_EXPORT = "Zero-rated (export)"
    EXEMPT = "Exempt"

    @property
    def tax_type(self) -> "TaxType":
        """The document-level TaxType this treatment corresponds to."""
        return _TAX_TREATMENT_TO_TAX_TYPE[self]


class BillingPaymentTerms(StrEnum):
    """Payment-terms options offered on a customer billing profile."""

    ON_RECEIPT = "On receipt"
    NET_7 = "7 days"
    NET_14 = "14 days"
    NET_30 = "30 days"
    NET_45 = "45 days"
    NET_60 = "60 days"

    @property
    def days(self) -> int:
        """Days from the invoice date to its due date."""
        if self is BillingPaymentTerms.ON_RECEIPT:
            return 0
        return int(self.value.split()[0])

    @classmethod
    def from_days(cls, days: int) -> "BillingPaymentTerms":
        """The option for a number of days; ValueError if there is none."""
        for terms in cls:
            if terms.days == days:
                return terms
        raise ValueError(
            "Payment terms must be one of "
            f"{', '.join(str(terms.days) for terms in cls)} days"
        )


class DealStage(StrEnum):
    """Open-pipeline stages of a Sales Desk deal, in order.

    An open deal can move to any of them, forwards or back. Won and lost are
    :class:`DealStatus` values, so the enum only holds the open stages.
    """

    ACTIVATION = "activation"
    QUALIFICATION = "qualification"
    PROPOSAL_QUOTE = "proposal_quote"
    NEGOTIATION = "negotiation"

    @property
    def label(self) -> str:
        """Human display label (verbatim from the Sales Desk designs)."""
        return _DEAL_STAGE_LABELS[self]

    @property
    def probability(self) -> Decimal:
        """Win probability used for the weighted pipeline value.

        Calibrated against the Pipeline.svg "Weighted" column:
        $2,700→$270 (10%), $5,760→$1,440 (25%), $11,880→$5,940 (50%),
        $51,840→$38,880 (75%).
        """
        return _DEAL_STAGE_PROBABILITIES[self]


_DEAL_STAGE_LABELS: dict["DealStage", str] = {
    DealStage.ACTIVATION: "Activation",
    DealStage.QUALIFICATION: "Qualification",
    DealStage.PROPOSAL_QUOTE: "Proposal & Quote",
    DealStage.NEGOTIATION: "Negotiation",
}

# The built-in defaults; an organisation's own are in its Sales Desk settings.
_DEAL_STAGE_PROBABILITIES: dict["DealStage", Decimal] = {
    DealStage(stage): Decimal(probability)
    for stage, probability in DEFAULT_DEAL_STAGE_PROBABILITIES.items()
}


class DealStatus(StrEnum):
    """Lifecycle status of a deal.

    OPEN deals sit in the pipeline; PARKED deals live in the future
    pipeline (with ``parked_until``/``resume_stage``); WON/LOST are closed,
    and can be reopened. A lost deal always has a reason.
    """

    OPEN = "open"
    WON = "won"
    LOST = "lost"
    PARKED = "parked"


class DealWonReason(StrEnum):
    """Reasons recorded on deals won before a win stopped needing one."""

    PRICE_PACKAGING = "Price & packaging"
    RELATIONSHIP_TRUST = "Relationship / trust"
    PRODUCT_FIT = "Product fit"
    MIGRATION_SUPPORT_OFFER = "Migration & support offer"
    FASTER_RESPONSE = "Faster response than competitor"


class DealLostReason(StrEnum):
    """Enumerated 'main reason we lost' options (deal-desk parity)."""

    PRICE_TOO_HIGH = "Price too high"
    LOST_TO_COMPETITOR = "Lost to competitor"
    BAD_TIMING = "Bad timing"
    NO_BUDGET = "No budget"
    WENT_DIRECT_TO_MICROSOFT = "Went direct to Microsoft"
    NO_DECISION = "No decision / went silent"


class DealActivityType(StrEnum):
    """What a line in a deal's history is about.

    Only a call, an email, a meeting or a note is logged by a person; the
    rest are written when the deal or one of its quotes changes.
    """

    CALL = "call"
    EMAIL = "email"
    MEETING = "meeting"
    NOTE = "note"
    STAGE = "stage"
    QUOTE = "quote"
    WON = "won"
    LOST = "lost"


class LoggedActivityType(StrEnum):
    """The activities a person can log on a deal."""

    CALL = "call"
    EMAIL = "email"
    MEETING = "meeting"
    NOTE = "note"


class FollowUpType(StrEnum):
    """How the next contact on a deal will happen."""

    CALL = "call"
    EMAIL = "email"
    MEETING = "meeting"


class DealCloseWindow(StrEnum):
    """Pipeline filter on the close date (expected, or actual once closed)."""

    OVERDUE = "overdue"
    NEXT_30_DAYS = "next_30_days"
    THIS_MONTH = "this_month"
    THIS_QUARTER = "this_quarter"
    NEXT_QUARTER = "next_quarter"


class DealFocus(StrEnum):
    """Pipeline filter on open deals that stand out."""

    ATTENTION = "attention"
    HIGH_VALUE = "high_value"
    FOLLOW_UP_OVERDUE = "follow_up_overdue"
    CLOSING_SOON = "closing_soon"
    STALLED = "stalled"


class OnboardingStatus(StrEnum):
    """Where an onboarding stands. Worked out from its tasks, never stored."""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    WAITING = "waiting"
    DONE = "done"


class OnboardingTab(StrEnum):
    """Onboarding list tabs. Waiting ones are active too."""

    ACTIVE = "active"
    WAITING = "waiting"
    DONE = "done"
    ALL = "all"


class PlannedDealType(StrEnum):
    """Why a planned deal is in the future pipeline."""

    NURTURE = "nurture"
    PARKED = "parked"


class PlannedDealTab(StrEnum):
    """Future pipeline tabs. Only ``moved`` shows those in the pipeline."""

    ALL = "all"
    PARKED = "parked"
    NURTURE = "nurture"
    MOVED = "moved"


class DashboardPeriod(StrEnum):
    """Sales Desk dashboard periods."""

    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"
    LAST_12_MONTHS = "last_12_months"


class CompanyStatus(StrEnum):
    """Where a Sales Desk company stands. Always derived, never stored."""

    PROSPECT = "prospect"
    ONBOARDING = "onboarding"
    CUSTOMER = "customer"


class DealTab(StrEnum):
    """Pipeline list tabs: All (6) · Open (4) · Won (1) · Lost (1)."""

    ALL = "all"
    OPEN = "open"
    WON = "won"
    LOST = "lost"


class TransactionType(StrEnum):
    """Transaction classification."""

    SALE = "sale"
    REFUND = "refund"
    PAYMENT = "payment"
    ADJUSTMENT = "adjustment"


class InvoiceStatus(StrEnum):
    """Invoice status.

    Only DRAFT, SENT and CANCELED are stored (:attr:`stored`). PARTIAL, PAID
    and OVERDUE are what a SENT invoice *shows as* on a given date; they are
    worked out from its payments and due date and never written down, so the
    status of a past date can always be reproduced.
    """

    DRAFT = "draft"  # Created but not sent
    SENT = "sent"  # Sent to customer, awaiting payment
    PARTIAL = "partial"  # Derived: part paid, not yet past due
    PAID = "paid"  # Derived: nothing left to pay
    OVERDUE = "overdue"  # Derived: past the due date with a balance
    CANCELED = "canceled"  # Voided/cancelled (immutable)

    @property
    def stored(self) -> "InvoiceStatus":
        """The stored status behind this one (derived ones are all SENT)."""
        if self in (InvoiceStatus.DRAFT, InvoiceStatus.CANCELED):
            return self
        return InvoiceStatus.SENT


class PaymentMethod(_StoredEnum):
    """Payment method types."""

    CASH = "cash"
    BANK_TRANSFER = "bank_transfer"
    CHECK = "check"
    CARD = "card"
    MOBILE_MONEY = "mobile_money"
    OTHER = "other"

    @property
    def label(self) -> str:
        """How the method reads on statements and exports."""
        return (
            "Cheque"
            if self is PaymentMethod.CHECK
            else self.value.capitalize().replace("_", " ")
        )


class TaxType(StrEnum):
    """Tax types for invoice line items."""

    VAT_16 = "vat_16"  # 16% VAT (Kenya standard)
    VAT_8 = "vat_8"  # Legacy unscoped 8% records; not valid for new documents
    PETROLEUM_VAT_13 = "petroleum_vat_13"
    PETROLEUM_VAT_8 = "petroleum_vat_8"
    VAT_0 = "vat_0"  # 0% VAT (zero-rated)
    EXEMPT = "exempt"  # Exempt from VAT
    NO_TAX = "no_tax"  # No tax


#: Compatibility mapping from the profile-level TaxTreatment display values
#: onto the existing document-level TaxType members. Kept next to TaxType so
#: any change to either taxonomy is reviewed against the other.
_TAX_TREATMENT_TO_TAX_TYPE: dict["TaxTreatment", "TaxType"] = {
    TaxTreatment.VAT_16: TaxType.VAT_16,
    TaxTreatment.ZERO_RATED_EXPORT: TaxType.VAT_0,
    TaxTreatment.EXEMPT: TaxType.EXEMPT,
}


class DiscountType(StrEnum):
    """Discount calculation types."""

    AMOUNT = "amount"  # Fixed amount
    PERCENTAGE = "percentage"  # Percentage of subtotal


class QuoteStatus(StrEnum):
    """Quote status.

    EXPIRED is derived, never stored: it is what a DRAFT or SENT quote shows
    as once its valid-until date has passed. APPROVED is the design's
    "Accepted".
    """

    DRAFT = "draft"
    SENT = "sent"
    APPROVED = "approved"
    INVOICED = "invoiced"
    EXPIRED = "expired"


class QuoteDisplayStatus(StrEnum):
    """Sales Desk display state of a quote (Quotes & pricing screen, #44).

    The design exports (``Quotes___Pricing.svg`` / ``App__3_.svg``) render
    exactly three states, mapped from the existing quote lifecycle:

    - ``Draft``   <- ``draft`` (still being built) and ``expired``
      (the offer lapsed; it needs rework before it can be re-sent)
    - ``Pending`` <- ``sent`` and ``approved`` (in flight with the
      customer; not yet posted to accounting)
    - ``Synced``  <- ``invoiced`` (converted to an invoice, i.e. pushed
      through to accounting)

    Display-only: the persisted lifecycle (:class:`QuoteStatus`) remains
    the source of truth and is always returned alongside this value.
    """

    DRAFT = "Draft"
    PENDING = "Pending"
    SYNCED = "Synced"

    @classmethod
    def from_quote_status(cls, status: "QuoteStatus | str") -> "QuoteDisplayStatus":
        """Map the persisted quote lifecycle onto the 3 display states."""
        return _QUOTE_STATUS_TO_DISPLAY[QuoteStatus(status)]


#: Lifecycle -> display-state mapping (kept next to the enums so a change
#: to either is reviewed against the other). Exhaustive over QuoteStatus.
_QUOTE_STATUS_TO_DISPLAY: dict[QuoteStatus, QuoteDisplayStatus] = {
    QuoteStatus.DRAFT: QuoteDisplayStatus.DRAFT,
    QuoteStatus.SENT: QuoteDisplayStatus.PENDING,
    QuoteStatus.APPROVED: QuoteDisplayStatus.PENDING,
    QuoteStatus.INVOICED: QuoteDisplayStatus.SYNCED,
    QuoteStatus.EXPIRED: QuoteDisplayStatus.DRAFT,
}


class SalesQuoteStatus(StrEnum):
    """Where a Sales Desk quote is: draft, sent, answered, then synced."""

    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    SYNCED = "synced"


class SalesQuoteDisplayStatus(StrEnum):
    """:class:`SalesQuoteStatus` plus expired, which is worked out from the
    valid-until date and never stored."""

    DRAFT = "draft"
    SENT = "sent"
    EXPIRED = "expired"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    SYNCED = "synced"


class SalesQuoteBilling(StrEnum):
    """How a Sales Desk quote line is billed.

    Seats are billed annually, with the organisation's discount, or monthly. A
    service is billed once.
    """

    ANNUAL = "annual"
    MONTHLY = "monthly"
    ONCE = "once"


class VendorStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class ProductKind(StrEnum):
    """How a product is priced.

    SEAT: per user per month. SERVICE: a one-off amount per unit.
    """

    SEAT = "seat"
    SERVICE = "service"


class ProductStatus(StrEnum):
    """Catalogue product lifecycle: active products can be quoted, inactive
    ones stay on the documents they already priced but cannot be picked for
    new ones. There is no deleted state: a product nothing refers to is
    deleted outright, one that is referenced can only be deactivated."""

    ACTIVE = "active"
    INACTIVE = "inactive"


class PayableTransactionStatus(StrEnum):
    PAID = "paid"
    PENDING = "pending"
    OVERDUE = "overdue"


class PurchaseCategory(_StoredEnum):
    """What a purchase is for (handoff §3). Drives cost of sales and reports."""

    SOFTWARE_LICENCES = "Software & licences"
    CLOUD_HOSTING = "Cloud & hosting"
    HARDWARE = "Hardware"
    INTERNET_TELECOMS = "Internet & telecoms"
    RENT_UTILITIES = "Rent & utilities"
    PROFESSIONAL_FEES = "Professional fees"
    OFFICE_SUPPLIES = "Office supplies"
    TRAVEL = "Travel"
    MARKETING = "Marketing"
    OTHER = "Other"


class ExpenseStatus(StrEnum):
    """Expense status.

    Only PENDING (the design's "Unpaid") and CANCELED are stored
    (:attr:`stored`). The others are what an open expense *shows as* on a
    given date, worked out from its payments and due date, as for
    :class:`InvoiceStatus`.
    """

    PENDING = "pending"  # Nothing paid, not yet past due
    PARTIAL = "partial"  # Derived: part paid, not yet past due
    PAID = "paid"  # Derived: nothing left to pay
    OVERDUE = "overdue"  # Derived: past the due date with a balance
    CANCELED = "canceled"

    @property
    def stored(self) -> "ExpenseStatus":
        """The stored status behind this one."""
        if self is ExpenseStatus.CANCELED:
            return self
        return ExpenseStatus.PENDING

    @property
    def label(self) -> str:
        """How the status reads on exports."""
        return _EXPENSE_STATUS_LABELS[self]


_EXPENSE_STATUS_LABELS: dict[ExpenseStatus, str] = {
    ExpenseStatus.PENDING: "Unpaid",
    ExpenseStatus.PARTIAL: "Partially paid",
    ExpenseStatus.PAID: "Paid",
    ExpenseStatus.OVERDUE: "Overdue",
    ExpenseStatus.CANCELED: "Cancelled",
}


class DocumentSource(StrEnum):
    """Upload context for ExpenseDocument.source."""

    FORM = "form"
    VIEW = "view"
    PAYMENT_MODAL = "payment_modal"


class PurchaseOrderStatus(StrEnum):
    """Purchase order status.

    Draft, pending, approved, sent, or cancelled is stored. PARTIAL and
    RECEIVED are derived from the quantities received against an approved or
    sent order. A purchase order is a commitment, never a payable: it takes
    no payments, and is billed by turning it into an expense.
    """

    DRAFT = "draft"
    PENDING = "pending"  # Submitted, waiting for approval
    APPROVED = "approved"  # Approved, not yet sent to the vendor
    SENT = "sent"
    PARTIAL = "partial"  # Derived: some of it received
    RECEIVED = "received"  # Derived: all of it received
    CANCELED = "canceled"

    @property
    def label(self) -> str:
        """How the status reads on exports."""
        return _PURCHASE_ORDER_STATUS_LABELS[self]


_PURCHASE_ORDER_STATUS_LABELS: dict[PurchaseOrderStatus, str] = {
    PurchaseOrderStatus.DRAFT: "Draft",
    PurchaseOrderStatus.PENDING: "Pending approval",
    PurchaseOrderStatus.APPROVED: "Approved",
    PurchaseOrderStatus.SENT: "Sent",
    PurchaseOrderStatus.PARTIAL: "Partially received",
    PurchaseOrderStatus.RECEIVED: "Received",
    PurchaseOrderStatus.CANCELED: "Cancelled",
}


class DocumentType(StrEnum):
    """Classification for attachments of purchase orders and expenses.

    Single source of truth consumed by the ORM model CHECK constraint,
    the Alembic migration, and the router validation — no raw string
    literals anywhere else.

    INVOICE : the bill/invoice being paid against.
    POP     : proof of payment (remittance advice, bank slip, etc.).
    OTHER   : PO-level attachments not linked to a specific payment.
    """

    INVOICE = "invoice"
    POP = "pop"
    OTHER = "other"

    @classmethod
    def db_check_values(cls) -> str:
        """Return the SQL IN-list literal for CHECK constraints.

        Usage in a CheckConstraint::

            CheckConstraint(
                f"document_type IN {DocumentType.db_check_values()}",
                name="ck_po_documents_valid_document_type",
            )
        """
        values = ", ".join(f"'{m.value}'" for m in cls)
        return f"({values})"
