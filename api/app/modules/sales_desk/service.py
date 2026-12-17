"""The Sales Desk dashboard, its notification counts and the CSV exports.

Reads only, in one snapshot (see ``SalesDeskServiceDep``), so the figures of a
response agree with each other. A dashboard is in one currency and leaves the
others out; nothing is converted. Parked deals are in no pipeline figure.
"""

import csv
import uuid
from collections.abc import Iterable, Iterator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Row
from sqlalchemy.orm import Session

from app.common.exceptions import BadRequestException
from app.common.financial import quantize_money
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.report_periods import add_months
from app.common.reporting_time import (
    fiscal_quarter_start,
    fiscal_year_start,
    reporting_date,
)
from app.constants.enums import (
    DashboardPeriod,
    DealActivityType,
    DealLostReason,
    DealStatus,
    DealTab,
)
from app.lib.config import settings
from app.modules.deals.models import Deal, DealActivity
from app.modules.deals.schemas import DealFilterParams, DealSummaryRow
from app.modules.deals.service import DealService
from app.modules.members.schemas import PersonResponse
from app.modules.sales_desk.queries import SalesDeskRepository, days_ago
from app.modules.sales_desk.schemas import (
    ActivityCounts,
    BookingsMonth,
    DealFigure,
    LostReasonLine,
    OpenPipeline,
    RecentUpdate,
    RepLine,
    SalesDeskDashboardResponse,
    SalesDeskNotificationsResponse,
)
from app.modules.settings import cache
from app.modules.statements.schemas import percent_of

_ZERO = Decimal("0.00")

#: Follow-ups planned up to this many days ahead are on the dashboard.
FOLLOW_UP_DAYS = 14

#: The dashboard counts what people logged in this many days.
ACTIVITY_DAYS = 30

#: Longest list on the dashboard.
LIST_LENGTH = 6

#: Columns of the pipeline export. Amounts are in the deal's own currency.
PIPELINE_EXPORT_COLUMNS = [
    "Deal",
    "Name",
    "Company",
    "Contact",
    "Owner",
    "Status",
    "Stage",
    "Currency",
    "Annual value",
    "Probability %",
    "Weighted value",
    "Expected close",
    "Closed on",
    "Lost reason",
    "Next follow-up",
    "Last activity",
]


# CSV safety


def _csv_safe_text(value: str | None) -> str:
    """Neutralize spreadsheet formula injection in free-text CSV cells.

    The ``csv`` module already handles structural escaping (quotes, commas,
    newlines); this guards cells that spreadsheet apps would otherwise
    evaluate. Applied to user-controlled text only — server-generated
    numbers are emitted as-is.
    """
    text = value or ""
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def write_csv_rows(rows: Iterable[list[str]], destination: str) -> int:
    """Write rows to ``destination`` as UTF-8 CSV; return the row count."""
    count = 0
    with open(destination, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


class SalesDeskService:
    """Read-only Sales Desk analytics service — never mutates state."""

    def __init__(self, db: Session, current_user=None) -> None:
        self.db = db
        self.current_user = current_user
        self.repo = SalesDeskRepository(db)

    @staticmethod
    def validate_export_size(row_count: int, export_name: str) -> None:
        """Reject an oversized synchronous CSV export (preflight and live)."""
        limit = settings.REPORT_EXPORT_MAX_ROWS
        if row_count > limit:
            raise BadRequestException(
                f"{export_name} export has more than {limit:,} rows; narrow "
                "the filters before exporting"
            )

    # Dashboard

    def get_dashboard(
        self,
        currency: str | None = None,
        period: DashboardPeriod = DashboardPeriod.QUARTER,
        owner_id: uuid.UUID | None = None,
        company_id: uuid.UUID | None = None,
    ) -> SalesDeskDashboardResponse:
        """Everything on the dashboard, in one currency: the one asked for, else
        the organisation's."""
        today = reporting_date()
        currency = currency or cache.load(self.db).money.reporting_currency
        filters = DealFilterParams(
            currency=currency,
            owner_id=owner_id,
            company_id=company_id,
        )
        start, end, months = period_window(period, today)
        closed = self.repo.closed_in(filters, start, end)
        won = _figure(row for row in closed if row.status == DealStatus.WON)
        lost = _figure(row for row in closed if row.status == DealStatus.LOST)
        closed_count = won.deal_count + lost.deal_count
        deals = self._deal_service()
        stages = deals.stage_totals(filters)
        return SalesDeskDashboardResponse(
            currency=currency,
            period=period,
            period_start=start,
            period_end=end - timedelta(days=1),
            pipeline=OpenPipeline(
                deal_count=sum(line.deal_count for line in stages),
                value=sum((line.value for line in stages), _ZERO),
                weighted_value=sum((line.weighted_value for line in stages), _ZERO),
            ),
            won=won,
            lost=lost,
            win_rate=percent_of(Decimal(won.deal_count), Decimal(closed_count)),
            stages=stages,
            bookings=self._bookings(filters, today),
            follow_ups=deals.build_rows(
                self.repo.follow_ups(
                    filters, today + timedelta(days=FOLLOW_UP_DAYS), LIST_LENGTH
                )
            ),
            recent_updates=[
                _update(activity)
                for activity in self.repo.recent_updates(filters, LIST_LENGTH)
            ],
            reps=self._reps(filters, currency, closed, months),
            activity=ActivityCounts(
                **self.repo.activity_counts(filters, days_ago(today, ACTIVITY_DAYS))
            ),
            lost_by_reason=[
                LostReasonLine(reason=reason, **figure.model_dump())
                for reason in DealLostReason
                if (
                    figure := _figure(
                        row
                        for row in closed
                        if row.status == DealStatus.LOST and row.close_reason == reason
                    )
                ).deal_count
            ],
            other_currencies=self.repo.open_in_other_currencies(filters),
        )

    def _bookings(self, filters: DealFilterParams, today: date) -> list[BookingsMonth]:
        """Won and lost value of the 12 months that end with this one."""
        first = add_months(today.replace(day=1), -11)
        values = {
            (int(year), int(month), status): value
            for year, month, status, value in self.repo.bookings(
                filters, first, add_months(first, 12)
            )
        }
        return [
            BookingsMonth(
                month=month,
                **{
                    status.value: values.get((month.year, month.month, status), _ZERO)
                    for status in (DealStatus.WON, DealStatus.LOST)
                },
            )
            for month in (add_months(first, index) for index in range(12))
        ]

    def _reps(
        self,
        filters: DealFilterParams,
        currency: str,
        closed: list[Row[Any]],
        months: int,
    ) -> list[RepLine]:
        quotas = cache.load(self.db).sales_desk
        open_of = {row[0]: row[1:] for row in self.repo.open_by_owner(filters)}
        lines = []
        for rep in self.repo.reps(
            filters.owner_id, (uuid.UUID(key) for key in quotas.rep_quotas)
        ):
            own = [row for row in closed if row.owner_id == rep.id]
            won = _figure(row for row in own if row.status == DealStatus.WON)
            count, value, weighted = open_of.get(rep.id, (0, _ZERO, _ZERO))
            yearly = quotas.yearly_quota(rep.id, currency)
            quota = quantize_money(yearly * months / 12) if yearly is not None else None
            lines.append(
                RepLine(
                    rep=PersonResponse.of(rep),
                    open=OpenPipeline(
                        deal_count=count, value=value, weighted_value=weighted
                    ),
                    won=won,
                    lost_count=sum(
                        row[3] for row in own if row.status == DealStatus.LOST
                    ),
                    quota=quota,
                    attainment=percent_of(won.value, quota) if quota else None,
                )
            )
        return lines

    # History

    def list_updates(
        self, params: PaginationParams, company_id: uuid.UUID
    ) -> PaginatedResponse[RecentUpdate]:
        """What happened on a company's deals, in any currency."""
        query = self.repo.updates(Deal.company_id == company_id)
        rows = query.offset(params.offset).limit(params.fetch_limit).all()
        return PaginatedResponse.create_from_window(
            [_update(activity) for activity in rows],
            params,
            total=query.count() if params.with_total else None,
        )

    # Notifications

    def get_notifications(
        self, owner_id: uuid.UUID | None = None
    ) -> SalesDeskNotificationsResponse:
        """Bell total and its groups."""
        today = reporting_date()
        due, upcoming = self.repo.planned_due_counts(today, owner_id)
        groups = {
            "companies_unsynced": self.repo.unsynced_companies_count(owner_id),
            "future_pipeline_due": due,
            "upcoming": upcoming,
            "stale_deals": self.repo.stalled_deals_count(today, owner_id),
        }
        return SalesDeskNotificationsResponse(total=sum(groups.values()), **groups)

    # CSV exports

    def count_pipeline_export_rows(
        self, filters: DealFilterParams, tab: DealTab
    ) -> int:
        """Exact preflight row count for the pipeline export."""
        return self._deal_service().pipeline_query(filters, tab).count()

    def iter_pipeline_export_rows(
        self, filters: DealFilterParams, tab: DealTab, *, batch_size: int
    ) -> Iterator[list[str]]:
        """The pipeline list as CSV rows: the same deals in the same order."""
        deals = self._deal_service()
        query = deals.pipeline_query(filters, tab)
        offset = 0
        while True:
            batch = deals.build_rows(query.offset(offset).limit(batch_size).all())
            for deal in batch:
                yield self._pipeline_export_row(deal)
            if len(batch) < batch_size:
                return
            offset += batch_size

    @staticmethod
    def _pipeline_export_row(deal: DealSummaryRow) -> list[str]:
        follow_up = deal.follow_up.date.isoformat() if deal.follow_up else ""
        return [
            deal.deal_number,
            _csv_safe_text(deal.name),
            _csv_safe_text(deal.company.name),
            _csv_safe_text(deal.company.contact),
            _csv_safe_text(deal.owner.name),
            deal.status.value,
            deal.stage_label,
            deal.currency,
            str(deal.value),
            f"{deal.probability:.0f}",
            str(deal.weighted_value),
            deal.expected_close.isoformat() if deal.expected_close else "",
            deal.closed_on.isoformat() if deal.closed_on else "",
            _csv_safe_text(deal.close_reason),
            follow_up,
            deal.last_activity_on.isoformat(),
        ]

    def dashboard_export_rows(self, **options: Any) -> list[list[str]]:
        """The dashboard as CSV, one section after another."""
        data = self.get_dashboard(**options)

        def figure(name: str, line: DealFigure) -> list[str]:
            return [name, str(line.value), str(line.deal_count)]

        rows: list[list[str]] = [
            ["Sales Desk dashboard"],
            ["Generated", reporting_date().isoformat()],
            ["Currency", data.currency],
            ["Period", data.period_start.isoformat(), data.period_end.isoformat()],
            [],
            ["Totals"],
            ["Figure", "Value", "Deals"],
            ["Pipeline (weighted)", str(data.pipeline.weighted_value), ""],
            figure("Pipeline", data.pipeline),
            figure("Won", data.won),
            figure("Lost", data.lost),
            ["Win rate %", "" if data.win_rate is None else str(data.win_rate), ""],
        ]
        sections: list[tuple[str, list[str], list[list[str]]]] = [
            (
                "Pipeline by stage",
                ["Stage", "Value", "Deals", "Weighted value"],
                [
                    [
                        line.stage_label,
                        str(line.value),
                        str(line.deal_count),
                        str(line.weighted_value),
                    ]
                    for line in data.stages
                ],
            ),
            (
                "Bookings, last 12 months",
                ["Month", "Won", "Lost"],
                [
                    [f"{line.month:%Y-%m}", str(line.won), str(line.lost)]
                    for line in data.bookings
                ],
            ),
            (
                "Sales reps",
                [
                    "Rep",
                    "Open deals",
                    "Weighted pipeline",
                    "Won",
                    "Won deals",
                    "Lost deals",
                    "Quota",
                    "Attainment %",
                ],
                [
                    [
                        _csv_safe_text(line.rep.name),
                        str(line.open.deal_count),
                        str(line.open.weighted_value),
                        str(line.won.value),
                        str(line.won.deal_count),
                        str(line.lost_count),
                        "" if line.quota is None else str(line.quota),
                        "" if line.attainment is None else str(line.attainment),
                    ]
                    for line in data.reps
                ],
            ),
            (
                "Lost by reason",
                ["Reason", "Value", "Deals"],
                [figure(line.reason.value, line) for line in data.lost_by_reason],
            ),
        ]
        for title, header, lines in sections:
            rows.extend([[], [title], header, *lines])
        return rows

    # Internals

    def _deal_service(self) -> DealService:
        return DealService(self.db, current_user=self.current_user)


def period_window(period: DashboardPeriod, today: date) -> tuple[date, date, int]:
    """First day, the day after the last one, and the months of quota it carries.
    Quarters and years follow the financial year."""
    if period == DashboardPeriod.LAST_12_MONTHS:
        tomorrow = today + timedelta(days=1)
        return add_months(tomorrow, -12), tomorrow, 12
    start, months = {
        DashboardPeriod.MONTH: (today.replace(day=1), 1),
        DashboardPeriod.QUARTER: (fiscal_quarter_start(today), 3),
        DashboardPeriod.YEAR: (fiscal_year_start(today), 12),
    }[period]
    return start, add_months(start, months), months


def _figure(rows: Iterable) -> DealFigure:
    """Add up (…, count, value) rows of :meth:`SalesDeskRepository.closed_in`."""
    count, value = 0, _ZERO
    for *_, number, amount in rows:
        count += number
        value += amount
    return DealFigure(deal_count=count, value=value)


def _update(activity: DealActivity) -> RecentUpdate:
    deal = activity.deal
    return RecentUpdate(
        deal_id=deal.id,
        deal_number=deal.deal_number,
        deal_name=deal.name,
        company_name=deal.company.name,
        type=DealActivityType(activity.type),
        note=activity.note,
        activity_date=activity.activity_date,
        author=PersonResponse.of(activity.author) if activity.author else None,
    )
