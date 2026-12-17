"""What a Sales Desk quote costs (handoff 5.7). The only place that works it out.

A seat is priced per user per month and quoted for a year, whether it is billed
monthly or annually; annual billing takes the organisation's discount off the
list price. A service is charged once. A line's own discount comes on top. The
unit price is rounded, and every total follows from the rounded price. Tax is
not part of it.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from app.common.financial import quantize_money
from app.constants.enums import ProductKind, SalesQuoteBilling

MONTHS_PER_YEAR = 12

_WHOLE = Decimal(100)


@dataclass(frozen=True)
class LinePrice:
    list_price: Decimal
    unit_price: Decimal
    list_total: Decimal
    line_total: Decimal
    is_annual_cost: bool


@dataclass(frozen=True)
class QuoteTotals:
    list_total: Decimal
    annual_total: Decimal
    one_off_total: Decimal

    @property
    def total(self) -> Decimal:
        return self.annual_total + self.one_off_total


def price_line(
    *,
    kind: ProductKind,
    list_price: Decimal,
    billing: SalesQuoteBilling,
    quantity: int,
    discount_pct: Decimal,
    annual_discount_pct: Decimal,
) -> LinePrice:
    share = (_WHOLE - discount_pct) / _WHOLE
    if billing == SalesQuoteBilling.ANNUAL:
        share *= (_WHOLE - annual_discount_pct) / _WHOLE
    unit_price = quantize_money(list_price * share)
    is_seat = kind == ProductKind.SEAT
    units = quantity * (MONTHS_PER_YEAR if is_seat else 1)
    return LinePrice(
        list_price=list_price,
        unit_price=unit_price,
        list_total=list_price * units,
        line_total=unit_price * units,
        is_annual_cost=is_seat,
    )


def add_up(lines: Iterable[LinePrice]) -> QuoteTotals:
    lines = list(lines)
    return QuoteTotals(
        list_total=sum((line.list_total for line in lines), Decimal("0.00")),
        annual_total=sum(
            (line.line_total for line in lines if line.is_annual_cost), Decimal("0.00")
        ),
        one_off_total=sum(
            (line.line_total for line in lines if not line.is_annual_cost),
            Decimal("0.00"),
        ),
    )
