"""Sales Desk analytics service (issue #45) — orchestration over the SQL.

Read-only: never flushes or commits. Under the sales-desk dependency the
session sits in ONE read-only REPEATABLE READ transaction (PostgreSQL,
mirroring the reports module), so every number inside a response — and
every row of an export — comes from the same snapshot and is internally
consistent.

Conventions:
- every monetary value is aggregated as a USD equivalent per the existing
  FX conventions (``app.common.fx``) and expressed in the requested
  reporting currency (USD by default), quantized to 2 dp on the aggregate;
- parked deals are excluded from ALL open aggregates (they live in the
  future pipeline);
- "this period" for the won/lost KPIs and the rep-vs-quota panel is the
  current org-local calendar QUARTER (the panel measures won value against
  the *quarterly* target owner setting);
- all date boundaries are org-local (``common/reporting_time``).
"""

import calendar
import csv
import logging
import uuid
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.common.exceptions import BadRequestException
from app.common.fx import convert_from_usd, usd_equivalent
from app.common.reporting_time import (
    fiscal_quarter_start,
    reporting_date,
    reporting_timezone,
)
from app.constants.enums import (
    Currency,
    DealLostReason,
    DealStage,
    DealStatus,
    DealTab,
)
from app.lib.config import settings
from app.modules.deals.schemas import DealFilterParams, DealSummaryRow
from app.modules.deals.service import DealService
from app.modules.members.schemas import PersonResponse
from app.modules.nurture.service import UPCOMING_WINDOW_DAYS
from app.modules.owner.service import (
    resolve_deal_stage_probabilities,
    resolve_rep_quarterly_targets,
)
from app.modules.sales_desk.queries import SalesDeskRepository
from app.modules.sales_desk.schemas import (
    BookingsMonth,
    ClosedPeriodKpi,
    CloseReasonLine,
    DashboardKpis,
    PipelineWeightedKpi,
    RecentCompany,
    RepQuotaLine,
    SalesDeskDashboardResponse,
    SalesDeskNotificationsResponse,
    StagePipelineLine,
    TotalArrPipelineKpi,
)

logger = logging.getLogger(__name__)

_ZERO = Decimal("0.00")
_TWO_PLACES = Decimal("0.01")

#: The desk's default reporting currency: every value is converted
#: server-side, into USD unless the caller selects another lens (#57).
DESK_CURRENCY = Currency.USD

#: Rows of the "Recently added companies" panel (Dashboard.svg shows 4).
RECENT_COMPANIES_LIMIT = 4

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


# Org-local time helpers


def _org_day_start_utc(day: date) -> datetime:
    """UTC instant at which the org-local calendar day begins."""
    return datetime.combine(day, time.min, tzinfo=reporting_timezone()).astimezone(UTC)


def _org_local_date(instant: datetime) -> date:
    """Org-local calendar date of a stored timestamp (naive == UTC)."""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    return instant.astimezone(reporting_timezone()).date()


def _quarter_start(day: date) -> date:
    """The financial quarter's first day (quarters follow the financial year)."""
    return fiscal_quarter_start(day)


def _add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    index = (year * 12 + (month - 1)) + delta
    return index // 12, index % 12 + 1


def _rolling_months(today: date) -> list[tuple[int, int]]:
    """The 12 (year, month) pairs ending with the current org-local month."""
    return [_add_months(today.year, today.month, offset) for offset in range(-11, 1)]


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


def _in_currency(usd_total: Decimal, currency: str) -> Decimal:
    """Express a USD-aggregated total in the reporting currency (2 dp).

    Aggregation always happens in USD (the FX table's pivot); the requested
    lens is applied once per reported figure, so ratio fields computed from
    the USD totals are unaffected by the conversion.
    """
    if currency == Currency.USD:
        return usd_total.quantize(_TWO_PLACES)
    return convert_from_usd(usd_total, currency)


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
        owner_id: uuid.UUID | None = None,
        currency: str = DESK_CURRENCY,
    ) -> SalesDeskDashboardResponse:
        """Everything Dashboard.svg renders, from one snapshot."""
        today = reporting_date()
        probabilities = resolve_deal_stage_probabilities(self.db)
        targets, default_target = resolve_rep_quarterly_targets(self.db)

        # Open aggregates (parked excluded by the query itself)
        open_rows = self.repo.open_deal_rows(owner_id)
        weighted_total = Decimal("0")
        arr_total = Decimal("0")
        stage_totals: dict[DealStage, list] = {
            stage: [Decimal("0"), 0] for stage in DealStage
        }
        for row in open_rows:
            usd = usd_equivalent(row.value, row.currency)
            arr_total += usd
            stage = DealStage(row.stage)
            weighted_total += usd * probabilities[stage]
            stage_totals[stage][0] += usd
            stage_totals[stage][1] += 1

        pipeline_by_stage = [
            StagePipelineLine(
                stage=stage,
                stage_label=stage.label,
                value=_in_currency(stage_totals[stage][0], currency),
                deal_count=stage_totals[stage][1],
                share=(
                    round(float(stage_totals[stage][0] / arr_total), 4)
                    if arr_total
                    else 0.0
                ),
            )
            for stage in DealStage
        ]

        # Won / lost this period (current org-local quarter)
        quarter_start = _quarter_start(today)
        next_q_year, next_q_month = _add_months(
            quarter_start.year, quarter_start.month, 3
        )
        closed_quarter = self.repo.closed_deal_rows(
            _org_day_start_utc(quarter_start),
            _org_day_start_utc(date(next_q_year, next_q_month, 1)),
            owner_id,
        )
        won_value = Decimal("0")
        lost_value = Decimal("0")
        won_count = 0
        lost_count = 0
        won_by_owner: dict[uuid.UUID, Decimal] = {}
        for row in closed_quarter:
            usd = usd_equivalent(row.value, row.currency)
            if row.status == DealStatus.WON.value:
                won_value += usd
                won_count += 1
                won_by_owner[row.owner_id] = won_by_owner.get(row.owner_id, _ZERO) + usd
            else:
                lost_value += usd
                lost_count += 1

        # Bookings — rolling 12 org-local months, real close dates
        months = _rolling_months(today)
        window_start = date(months[0][0], months[0][1], 1)
        end_year, end_month = _add_months(today.year, today.month, 1)
        closed_window = self.repo.closed_deal_rows(
            _org_day_start_utc(window_start),
            _org_day_start_utc(date(end_year, end_month, 1)),
            owner_id,
        )
        buckets: dict[tuple[int, int], list] = {
            key: [Decimal("0"), Decimal("0")] for key in months
        }
        for row in closed_window:
            closed_on = _org_local_date(row.closed_at)
            key = (closed_on.year, closed_on.month)
            if key not in buckets:  # defensive: boundary-instant drift
                continue
            usd = usd_equivalent(row.value, row.currency)
            if row.status == DealStatus.WON.value:
                buckets[key][0] += usd
            else:
                buckets[key][1] += usd
        bookings = [
            BookingsMonth(
                label=calendar.month_abbr[month],
                won_value=_in_currency(buckets[(year, month)][0], currency),
                lost_value=_in_currency(buckets[(year, month)][1], currency),
            )
            for year, month in months
        ]

        # Rep pipeline vs. quota: won value (this quarter) vs quarterly target.
        # Attainment is computed on the USD figures, so the lens cannot move it.
        rep_quota = []
        for owner in self.repo.deal_owners(owner_id):
            quota = targets.get(owner.id, default_target)
            rep_won = won_by_owner.get(owner.id, _ZERO).quantize(_TWO_PLACES)
            rep_quota.append(
                RepQuotaLine(
                    user=PersonResponse.of(owner),
                    won_value=_in_currency(rep_won, currency),
                    quota=_in_currency(quota, currency),
                    percent=(round(float(rep_won / quota), 4) if quota else 0.0),
                )
            )

        recent_companies = [
            RecentCompany(
                id=str(company.id),
                name=company.name,
                industry=company.industry,
                contact=company.contact or "",
                currency=company.currency,
                created_date=_org_local_date(company.created_at),
            )
            for company in self.repo.recent_companies(owner_id, RECENT_COMPANIES_LIMIT)
        ]

        return SalesDeskDashboardResponse(
            currency=currency,
            kpis=DashboardKpis(
                pipeline_weighted=PipelineWeightedKpi(
                    value=_in_currency(weighted_total, currency),
                    open_deal_count=len(open_rows),
                ),
                total_arr_pipeline=TotalArrPipelineKpi(
                    value=_in_currency(arr_total, currency)
                ),
                won_this_period=ClosedPeriodKpi(
                    value=_in_currency(won_value, currency), deal_count=won_count
                ),
                lost_this_period=ClosedPeriodKpi(
                    value=_in_currency(lost_value, currency), deal_count=lost_count
                ),
            ),
            bookings_12_months=bookings,
            pipeline_by_stage=pipeline_by_stage,
            close_reasons=self._close_reason_lines(owner_id),
            rep_quota=rep_quota,
            recent_companies=recent_companies,
        )

    # Notifications

    def get_notifications(
        self, owner_id: uuid.UUID | None = None
    ) -> SalesDeskNotificationsResponse:
        """Bell total + grouped counts; total is ALWAYS the sum of groups."""
        today = reporting_date()
        upcoming_cutoff = today + timedelta(days=UPCOMING_WINDOW_DAYS)

        companies_unsynced = self.repo.unsynced_companies_count(owner_id)
        due_nurture, upcoming_nurture = self.repo.nurture_due_counts(
            today, upcoming_cutoff, owner_id
        )
        due_parked, upcoming_parked = self.repo.parked_due_counts(
            today, upcoming_cutoff, owner_id
        )
        stale_deals = self.repo.stalled_deals_count(today, owner_id)

        future_pipeline_due = due_nurture + due_parked
        upcoming = upcoming_nurture + upcoming_parked
        return SalesDeskNotificationsResponse(
            total=companies_unsynced + future_pipeline_due + upcoming + stale_deals,
            companies_unsynced=companies_unsynced,
            future_pipeline_due=future_pipeline_due,
            upcoming=upcoming,
            stale_deals=stale_deals,
        )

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

    def dashboard_export_rows(self, owner_id: uuid.UUID | None = None) -> list[list]:
        """The dashboard payload flattened into sectioned CSV rows."""
        dashboard = self.get_dashboard(owner_id)
        kpis = dashboard.kpis
        rows: list[list] = [
            ["Sales Desk dashboard export"],
            ["Generated (org-local)", reporting_date().isoformat()],
            ["Owner filter", str(owner_id) if owner_id else "All owners"],
            ["Currency", dashboard.currency],
            [],
            ["KPIs"],
            ["Metric", "Value (USD)", "Deals"],
            [
                "Pipeline (weighted)",
                str(kpis.pipeline_weighted.value),
                str(kpis.pipeline_weighted.open_deal_count),
            ],
            ["Total ARR pipeline", str(kpis.total_arr_pipeline.value), ""],
            [
                "Won this period",
                str(kpis.won_this_period.value),
                str(kpis.won_this_period.deal_count),
            ],
            [
                "Lost this period",
                str(kpis.lost_this_period.value),
                str(kpis.lost_this_period.deal_count),
            ],
            [],
            ["Bookings — 12 months"],
            ["Month", "Won (USD)", "Lost (USD)"],
        ]
        rows.extend(
            [month.label, str(month.won_value), str(month.lost_value)]
            for month in dashboard.bookings_12_months
        )
        rows.extend([[], ["Active pipeline by stage"]])
        rows.append(["Stage", "Value (USD)", "Deals", "Share"])
        rows.extend(
            [
                _csv_safe_text(line.stage_label),
                str(line.value),
                str(line.deal_count),
                str(line.share),
            ]
            for line in dashboard.pipeline_by_stage
        )
        rows.extend([[], ["Rep pipeline vs. quota"]])
        rows.append(["Rep", "Won (USD)", "Quota (USD)", "Percent"])
        rows.extend(
            [
                _csv_safe_text(line.user.name),
                str(line.won_value),
                str(line.quota),
                str(line.percent),
            ]
            for line in dashboard.rep_quota
        )
        rows.extend([[], ["Recently added companies"]])
        rows.append(["Name", "Industry", "Contact", "Currency", "Created"])
        rows.extend(
            [
                _csv_safe_text(company.name),
                _csv_safe_text(company.industry or ""),
                _csv_safe_text(company.contact),
                company.currency,
                company.created_date.isoformat(),
            ]
            for company in dashboard.recent_companies
        )
        return rows

    # Internals

    def _deal_service(self) -> DealService:
        """DealService on the same session: the export reads the exact

        filtered + ordered query the pipeline list serves.
        """
        return DealService(self.db, current_user=self.current_user)

    def _close_reason_lines(self, owner_id: uuid.UUID | None) -> list[CloseReasonLine]:
        """One bar per lost reason (all six, zero-count bars included, #57).

        Shares are fractions of the lost deals in scope, so the bars answer
        "why do we lose" rather than diluting against won deals.
        """
        counts = dict(self.repo.lost_reason_counts(owner_id))
        lost_total = sum(counts.values())
        return [
            CloseReasonLine(
                reason=reason,
                count=counts.get(reason.value, 0),
                share=(
                    round(counts.get(reason.value, 0) / lost_total, 4)
                    if lost_total
                    else 0.0
                ),
            )
            for reason in DealLostReason
        ]
