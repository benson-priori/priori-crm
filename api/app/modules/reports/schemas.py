"""Pydantic response schemas for the reports module.

Decimal amounts are serialized as strings. The period reports carry a
:class:`ReportPeriod`; paid, balance, outstanding, overdue and status are as of
its last day (or today, when it ends later).

Aged AR/AP schemas are point-in-time (no period range): as_of_date marks
the snapshot date. AgingBuckets carries the five standard buckets
used by all accounting systems (QuickBooks, Xero, Sage).
"""

from datetime import date
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field

from app.common.currencies import CurrencyCode
from app.common.pagination import PaginationMetadata
from app.common.report_periods import Granularity
from app.modules.statements.schemas import ReportPeriod, change_percent

# Shared


class ReportMetrics(BaseModel):
    """The totals of a report, over one period."""

    def changes_from(self, previous: Self | None) -> dict[str, float | None]:
        """Percent change of every amount and count against ``previous``."""
        if previous is None:
            return {}
        return {
            name: change_percent(
                Decimal(getattr(self, name)), Decimal(getattr(previous, name))
            )
            for name in type(self).model_fields
        }


class PeriodReport[Metrics: ReportMetrics](BaseModel):
    """A report's totals beside those of the comparison period."""

    period: ReportPeriod
    currency: CurrencyCode
    metrics: Metrics
    comparison: Metrics | None = Field(
        None, description="The same totals over the comparison period"
    )
    changes: dict[str, float | None] = Field(
        default_factory=dict,
        description=(
            "Percent change of each metric; empty without a comparison, null where "
            "the comparison is zero"
        ),
    )


class BilledBucket(BaseModel):
    """Documents and payments of one week or month of the chart."""

    bucket_start: date
    bucket_end: date
    billed: Decimal = Field(description="Including VAT, by document date")
    paid: Decimal = Field(description="By payment date")


# Sales Report Schemas


class SalesSummaryMetrics(ReportMetrics):
    """Top-line sales figures."""

    subtotal: Decimal = Field(description="Line totals before discount and VAT")
    discount_total: Decimal = Field(description="Discounts given")
    net_revenue: Decimal = Field(
        description="Total sales: after the discount, excluding VAT"
    )
    tax_collected: Decimal = Field(description="VAT on the invoices")
    total_invoiced: Decimal = Field(description="Including VAT")
    invoice_count: int
    collected: Decimal = Field(
        description="Payments received in the period, for any invoice"
    )
    payment_count: int
    outstanding_balance: Decimal = Field(
        description="Owed on every invoice dated up to the period end"
    )
    overdue_balance: Decimal
    overdue_count: int
    customer_credit: Decimal = Field(
        description="Paid beyond what was invoiced; not taken off outstanding"
    )


class SalesByCustomer(BaseModel):
    """A customer with activity in the period or a balance at its end."""

    customer_id: UUID
    customer_name: str
    invoice_count: int
    net_revenue: Decimal
    invoiced: Decimal
    collected: Decimal
    outstanding: Decimal
    overdue: Decimal
    credit: Decimal


class SalesByItem(BaseModel):
    """Net sales of one item; the items add up to total sales."""

    item: str
    invoice_count: int
    net_revenue: Decimal


class SalesReportSummaryResponse(PeriodReport[SalesSummaryMetrics]):
    """Sales report: totals, then by customer and by item."""

    customers: list[SalesByCustomer]
    items: list[SalesByItem]
    granularity: Granularity
    buckets: list[BilledBucket]


class SalesLedgerEntry(BaseModel):
    """One invoice, as it stood at the period end."""

    id: UUID
    customer_id: UUID
    customer_name: str
    reference: str
    number: str
    due_date: date
    date: date
    status: str
    currency: str
    subtotal: Decimal
    discount: Decimal
    net_revenue: Decimal = Field(description="After the discount, excluding VAT")
    tax: Decimal
    amount: Decimal = Field(description="Including VAT")
    amount_paid: Decimal
    balance_due: Decimal = Field(description="Negative when overpaid")


class StatusCounts(BaseModel):
    """Documents per status at the period end, for the filter tabs."""

    all: int
    partial: int = 0
    paid: int = 0
    overdue: int = 0


class SalesStatusCounts(StatusCounts):
    sent: int = 0


class PurchasesStatusCounts(StatusCounts):
    pending: int = 0


# Purchases Report Schemas


class PurchasesSummaryMetrics(ReportMetrics):
    """Expense figures, with purchase orders kept apart as commitments."""

    total_expenses: Decimal = Field(description="Including VAT")
    actual_spend: Decimal = Field(description="After the discount, excluding VAT")
    input_vat_estimate: Decimal = Field(
        description="VAT on the expenses, before checking what can be claimed"
    )
    expense_count: int
    paid: Decimal = Field(description="Payments made in the period, for any expense")
    payment_count: int
    outstanding_payables: Decimal = Field(
        description="Owed on every expense dated up to the period end"
    )
    overdue_payables: Decimal
    overdue_count: int
    vendor_credit: Decimal = Field(
        description="Paid beyond what was billed; not taken off outstanding"
    )
    po_count: int
    po_ordered: Decimal = Field(
        description="Orders placed in the period, including VAT: commitments, not spend"
    )
    po_billed: Decimal
    po_not_yet_billed: Decimal


class PurchasesByVendor(BaseModel):
    """A vendor with activity in the period or a balance at its end."""

    vendor_id: UUID
    vendor_name: str
    expense_count: int
    actual_spend: Decimal
    billed: Decimal
    paid: Decimal
    outstanding: Decimal
    overdue: Decimal
    credit: Decimal


class PurchasesByCategory(BaseModel):
    """Expenses of one category; the categories add up to the totals."""

    category: str
    expense_count: int
    net: Decimal
    total: Decimal


class PurchasesReportSummaryResponse(PeriodReport[PurchasesSummaryMetrics]):
    """Purchases report: totals, then by vendor and by category."""

    vendors: list[PurchasesByVendor]
    categories: list[PurchasesByCategory]
    granularity: Granularity
    buckets: list[BilledBucket]


class PurchasesLedgerEntry(BaseModel):
    """One expense, as it stood at the period end."""

    id: UUID
    vendor_id: UUID
    vendor_name: str
    reference: str
    number: str
    vendor_reference: str | None
    po_reference: str | None
    category: str
    due_date: date
    date: date
    status: str
    currency: str
    net: Decimal = Field(description="After the discount, excluding VAT")
    tax: Decimal
    amount: Decimal = Field(description="Including VAT")
    amount_paid: Decimal
    balance_due: Decimal = Field(description="Negative when overpaid")


class PurchaseOrderEntry(BaseModel):
    """One order, with what is billed on it so far."""

    id: UUID
    vendor_id: UUID
    vendor_name: str
    reference: str
    number: str
    date: date
    status: str
    currency: str
    ordered: Decimal = Field(description="Including VAT")
    billed: Decimal
    not_yet_billed: Decimal = Field(description="Ordered less billed, never negative")


# Tax Report Schemas

VAT_RECONCILIATION_LABEL: Literal["VAT reconciliation estimate"] = (
    "VAT reconciliation estimate"
)
VAT_FILING_WARNING = (
    "This estimate is not a VAT return or filing-ready output. Confirm it against "
    "eTIMS records, customs records, credit and debit notes, and the KRA "
    "auto-populated return before filing."
)


class TaxSummaryMetrics(ReportMetrics):
    """Estimated VAT position before KRA evidence reconciliation."""

    taxable_sales: Decimal = Field(description="Standard-rated sales, excluding VAT")
    vat_collected: Decimal = Field(description="Output VAT, on invoices")
    taxable_purchases: Decimal = Field(
        description="Standard-rated expenses, excluding VAT"
    )
    input_vat_estimate: Decimal = Field(
        description="Input VAT, on expense records only, before eligibility review"
    )
    net_vat_estimate: Decimal = Field(
        description="Output less input VAT: payable when positive, else recoverable"
    )


class TaxByTypeRow(BaseModel):
    """Taxable base and tax amount for one explicit type/rate combination."""

    tax_type: str
    tax_rate: Decimal | None = Field(
        default=None,
        description="Rate as a fraction; null for exempt/no-tax classifications",
    )
    taxable_value: Decimal = Field(
        description="Recognized taxable base represented by this classification"
    )
    tax_amount: Decimal
    document_count: int = Field(
        default=0,
        description="Distinct source-document count for this type/rate combination",
    )


class TaxConversion(BaseModel):
    """Foreign-currency documents the report in shillings includes."""

    currencies: list[str] = Field(default_factory=list)
    converted_document_count: int = 0
    estimated_document_count: int = Field(
        0,
        description=(
            "Of those, the ones without an exchange rate of their own, converted "
            "at the organisation's rate (Settings > Money and tax)"
        ),
    )
    settings_rates: dict[str, Decimal] = Field(
        default_factory=dict,
        description="The organisation's rate for each of the currencies",
    )


class TaxReportResponse(PeriodReport[TaxSummaryMetrics]):
    """Tax report: VAT position + per-type breakdowns for sales and purchases."""

    report_label: Literal["VAT reconciliation estimate"] = VAT_RECONCILIATION_LABEL
    filing_warning: str = VAT_FILING_WARNING
    limitations: list[str] = Field(default_factory=list)
    conversion: TaxConversion
    sales_by_tax_type: list[TaxByTypeRow]
    purchases_by_tax_type: list[TaxByTypeRow]


class TaxTransaction(BaseModel):
    """One document's VAT, in the report's currency."""

    document_id: UUID
    document_type: Literal["invoice", "expense"]
    reference: str
    number: str
    date: date
    party_name: str
    vendor_reference: str | None
    net: Decimal
    standard_rated: Decimal = Field(description="The part taxed at 16%")
    tax_amount: Decimal
    original_currency: str
    exchange_rate: Decimal = Field(description="1 when nothing was converted")
    rate_estimated: bool = Field(
        description="Converted at the organisation's rate: the document has none"
    )


# Aged Receivables Schemas


class AgingBuckets(BaseModel):
    """Balance split across the five standard aging buckets.

    Industry standard: Current (not yet due), 1-30, 31-60, 61-90, 90+ days.
    All major accounting systems (QuickBooks, Xero, Sage) use this structure.
    """

    current: Decimal = Decimal("0.00")
    days_1_30: Decimal = Decimal("0.00")
    days_31_60: Decimal = Decimal("0.00")
    days_61_90: Decimal = Decimal("0.00")
    days_90_plus: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")

    @classmethod
    def from_bucket_dict(cls, d: dict) -> "AgingBuckets":
        """Construct from the {bucket_key: amount} dict returned by queries."""
        current = d.get("current", Decimal("0"))
        b1_30 = d.get("1_30", Decimal("0"))
        b31_60 = d.get("31_60", Decimal("0"))
        b61_90 = d.get("61_90", Decimal("0"))
        b90p = d.get("90_plus", Decimal("0"))
        return cls(
            current=current,
            days_1_30=b1_30,
            days_31_60=b31_60,
            days_61_90=b61_90,
            days_90_plus=b90p,
            total=current + b1_30 + b31_60 + b61_90 + b90p,
        )


class AgedReceivableRow(BaseModel):
    """One customer row in the aged AR summary grid."""

    customer_id: UUID
    customer_name: str
    current: Decimal
    days_1_30: Decimal
    days_31_60: Decimal
    days_61_90: Decimal
    days_90_plus: Decimal
    total: Decimal


class AgedReceivablesSummaryResponse(BaseModel):
    """Aged receivables: totals header + per-customer breakdown.

    Point-in-time snapshot: as_of_date is today UTC.
    No date range filter — aging is always computed as of today.
    """

    currency: str
    as_of_date: date
    totals: AgingBuckets
    customers: list[AgedReceivableRow]


class AgedReceivableDetailRow(BaseModel):
    """One invoice row in the aged AR detail table."""

    id: UUID
    customer_name: str
    reference: str
    number: str
    transaction_date: date
    due_date: date
    status: str
    total_due: Decimal
    amount_paid: Decimal
    balance_due: Decimal
    bucket: str = Field(
        description="Aging bucket: current | 1_30 | 31_60 | 61_90 | 90_plus"
    )
    days_overdue: int = Field(
        description="Negative = not yet due; 0 = due today; positive = days overdue"
    )


class AgedReceivablesDetailResponse(BaseModel):
    """Paginated aged AR invoice rows."""

    currency: str
    as_of_date: date
    items: list[AgedReceivableDetailRow]
    metadata: PaginationMetadata


# Aged Payables Schemas


class AgedPayableRow(BaseModel):
    """One vendor row in the aged AP summary grid."""

    vendor_id: UUID
    vendor_name: str
    current: Decimal
    days_1_30: Decimal
    days_31_60: Decimal
    days_61_90: Decimal
    days_90_plus: Decimal
    total: Decimal


class AgedPayablesSummaryResponse(BaseModel):
    """Aged payables: totals header + per-vendor breakdown.

    Expense payables only, bucketed by due_date. Purchase orders are commitments.
    """

    currency: str
    as_of_date: date
    totals: AgingBuckets
    vendors: list[AgedPayableRow]


class AgedPayableDetailRow(BaseModel):
    """One expense row in the aged AP detail table."""

    source_id: UUID
    source_type: Literal["expense"]
    vendor_name: str
    reference: str
    number: str
    entry_date: date
    due_date: date
    status: str
    total_due: Decimal
    amount_paid: Decimal
    balance_due: Decimal
    bucket: str
    days_overdue: int


class AgedPayablesDetailResponse(BaseModel):
    """Paginated aged AP rows (expenses only)."""

    currency: str
    as_of_date: date
    items: list[AgedPayableDetailRow]
    metadata: PaginationMetadata
