"""Sales Desk deals: add, change, move, close, reopen, park, log and list.

Methods only flush; the request commits. Every change bumps the deal's version
and writes an audit event, and everything worth telling the next person adds a
line to the deal's history. What a deal is worth and whether it needs attention
is worked out in :mod:`app.modules.deals.rules`.
"""

import logging
import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, ClassVar

from sqlalchemy import case, func
from sqlalchemy.orm import Query

from app.common.audit import record_audit_event, status_value
from app.common.currencies import require_enabled
from app.common.database import assert_version, lock_rows
from app.common.document_format import format_document_date
from app.common.document_service import ServiceBase, StateMachineMixin
from app.common.exceptions import (
    BadRequestException,
    NotFoundException,
    ValidationException,
)
from app.common.fx import usd_equivalent
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reference import ReferenceGenerator
from app.common.reporting_time import reporting_date
from app.common.search import build_search_clause
from app.constants.enums import (
    DealActivityType,
    DealFocus,
    DealStage,
    DealStatus,
    DealTab,
    QuoteDisplayStatus,
    QuoteStatus,
)
from app.modules.auth.models import User
from app.modules.companies.models import Company
from app.modules.deals import rules
from app.modules.deals.models import Deal, DealActivity
from app.modules.deals.schemas import (
    DealActivityCreate,
    DealActivityResponse,
    DealAttentionCounts,
    DealBillingProfileResponse,
    DealCloseRequest,
    DealCompany,
    DealCreate,
    DealFilterParams,
    DealPipelineSummary,
    DealQuoteSummary,
    DealResponse,
    DealStageTotal,
    DealSummaryRow,
    DealUpdate,
    FollowUp,
    FollowUpResponse,
)
from app.modules.members.schemas import PersonResponse
from app.modules.members.service import require_member
from app.modules.quotes.models import Quote
from app.modules.sales_quotes.models import SalesQuote
from app.modules.settings import cache

if TYPE_CHECKING:
    from app.modules.nurture.service import NurtureService

logger = logging.getLogger(__name__)

_CLOSED_LABELS = {DealStatus.WON: "Won", DealStatus.LOST: "Lost"}
_PARKED_LABEL = "Future pipeline"

#: A reopened deal whose close date has passed gets this many more days.
REOPENED_CLOSE_DAYS = 14

_TAB_STATUS = {
    DealTab.OPEN: DealStatus.OPEN,
    DealTab.WON: DealStatus.WON,
    DealTab.LOST: DealStatus.LOST,
}

_AUDITED = (
    "deal_number",
    "name",
    "description",
    "company_id",
    "owner_id",
    "value",
    "currency",
    "stage",
    "status",
    "expected_close",
    "probability",
    "follow_up_on",
    "follow_up_type",
    "follow_up_note",
    "close_reason",
    "close_note",
    "parked_until",
)


class DealService(StateMachineMixin, ServiceBase):
    """Every read and write of Sales Desk deals."""

    _document_noun = "deal"

    ALLOWED_TRANSITIONS: ClassVar[dict[DealStatus, list[DealStatus]]] = {
        DealStatus.OPEN: [DealStatus.WON, DealStatus.LOST, DealStatus.PARKED],
        DealStatus.PARKED: [DealStatus.OPEN],
        DealStatus.WON: [DealStatus.OPEN],
        DealStatus.LOST: [DealStatus.OPEN],
    }

    # Write

    def create(
        self,
        data: DealCreate,
        user_id: uuid.UUID | None = None,
        history: str | None = None,
    ) -> Deal:
        """Open a deal. ``history`` replaces its first line."""
        company = self._company(data.company_id)
        owner = require_member(self._db, data.owner_id)
        currency = data.currency or company.currency
        self._take_on_currency(company, currency)
        self._check_follow_up(data.follow_up)

        description = (data.description or "").strip() or None
        deal = Deal(
            deal_number=ReferenceGenerator(self._db).next_number("DL", "deal_number"),
            name=data.name,
            description=description,
            company_id=company.id,
            owner_id=data.owner_id,
            value=data.value,
            currency=currency,
            expected_close=data.expected_close,
            probability=data.probability,
            stage=data.stage.value,
            status=DealStatus.OPEN.value,
            created_by=user_id,
        )
        self._set_follow_up(deal, data.follow_up)
        self._db.add(deal)
        self._db.flush()

        self._record(
            deal,
            DealActivityType.NOTE,
            history
            or "Opportunity created" + (f" — {description}" if description else ""),
        )
        self._audit(deal, "created", actor_id=user_id)
        self._notify_assigned(deal, owner, company.name, user_id)
        return deal

    def update(
        self, deal_id: uuid.UUID, data: DealUpdate, expected_version: int
    ) -> Deal:
        """Change the fields sent; a new owner or value goes in the history."""
        deal = self.get_by_id(deal_id)
        assert_version(self._db, Deal, deal_id, expected_version)
        changes = {
            key: value
            for key, value in data.model_dump(exclude_unset=True).items()
            if value != getattr(deal, key)
        }
        for required in (
            "company_id",
            "owner_id",
            "name",
            "value",
            "currency",
            "expected_close",
            "stage",
        ):
            if required in changes and changes[required] is None:
                raise _required(required)
        stage = changes.pop("stage", None)
        if "description" in changes:
            changes["description"] = (changes["description"] or "").strip() or None

        if stage is not None or "probability" in changes:
            self._require_open(deal, "change the stage or probability of")
        self._check_commercial_lock(deal, changes)
        if "company_id" in changes or "currency" in changes:
            self._take_on_currency(
                self._company(changes.get("company_id", deal.company_id)),
                changes.get("currency", deal.currency),
            )
        new_owner = (
            require_member(self._db, changes["owner_id"])
            if "owner_id" in changes
            else None
        )
        if not changes and stage is None:
            return deal

        before = self._snapshot(deal)
        if stage is not None:
            self._move(deal, stage)
        for key, value in changes.items():
            setattr(deal, key, value)
        deal.version += 1
        self._db.flush()
        self._db.refresh(deal, ["company", "owner"])
        if new_owner is not None:
            self._record(
                deal,
                DealActivityType.NOTE,
                f"Reassigned to {PersonResponse.of(new_owner).name}",
            )
        if "value" in changes:
            self._record_value(deal)
        self._audit(deal, "updated", before=before)
        if deal.status == DealStatus.PARKED:
            self._future_pipeline().hold(deal)
        if new_owner is not None:
            self._notify_assigned(deal, new_owner, deal.company.name, self.actor_id)
        return deal

    def set_value(self, deal: Deal, value: Decimal) -> None:
        """Make a locked deal worth what was quoted."""
        if deal.value == value:
            return
        before = self._snapshot(deal)
        deal.value = value
        deal.version += 1
        self._record_value(deal)
        self._audit(deal, "updated", before=before)

    def _record_value(self, deal: Deal) -> None:
        self._record(
            deal,
            DealActivityType.NOTE,
            f"Value changed to {deal.currency} {deal.value:,.2f}",
        )

    def log_quote(self, deal: Deal, note: str) -> None:
        """Tell the history what happened to one of the deal's quotes."""
        self._record(deal, DealActivityType.QUOTE, note)

    def delete(self, deal_id: uuid.UUID) -> None:
        """Delete a deal that is not closed and has no issued quote, with its
        draft Sales Desk quotes."""
        from app.modules.sales_quotes.service import SalesQuoteService

        deal = self.lock(deal_id)
        if deal.is_closed:
            raise BadRequestException(
                detail="A won or lost deal is part of the history and stays.",
                field="status",
            )
        SalesQuoteService(self._db, current_user=self._current_user).delete_drafts_of(
            deal
        )
        issued = (
            self._db.query(Quote.id)
            .filter(Quote.deal_id == deal_id, Quote.status != QuoteStatus.DRAFT)
            .first()
        )
        if issued is not None:
            raise BadRequestException(
                detail="This deal has a quote that is no longer a draft.",
                field="quotes",
            )
        self._future_pipeline().deal_deleted(deal)
        self._audit(deal, "hard_deleted")
        self._db.delete(deal)
        self._db.flush()

    # Moving through the pipeline

    def move(self, deal_id: uuid.UUID, stage: DealStage) -> Deal:
        """Move an open deal to any stage. Its own probability is forgotten."""
        deal = self.lock(deal_id)
        self._require_open(deal, "move")
        before = self._snapshot(deal)
        if self._move(deal, stage):
            deal.version += 1
            self._db.flush()
            self._audit(deal, "stage_changed", before=before)
        return deal

    def _move(self, deal: Deal, stage: DealStage) -> bool:
        if deal.stage == stage:
            return False
        was = DealStage(deal.stage)
        deal.stage = stage.value
        deal.probability = None
        self._record(
            deal, DealActivityType.STAGE, f"Moved from {was.label} to {stage.label}"
        )
        return True

    def close(self, deal_id: uuid.UUID, data: DealCloseRequest) -> Deal:
        """Win or lose an open deal. A win starts the company's onboarding,
        unless one is already under way."""
        deal = self.lock(deal_id)
        before = self._snapshot(deal)
        status = DealStatus(data.result)
        note = (data.note or "").strip() or None
        self._transition(deal, status)
        deal.close_reason = data.reason.value if data.reason else None
        deal.close_note = note
        deal.closed_at = datetime.now(UTC)
        self._set_follow_up(deal, None)
        self._db.flush()

        outcome = deal.close_reason or "Deal won"
        self._record(
            deal,
            DealActivityType(status.value),
            f"{outcome} — {note}" if note else outcome,
        )
        self._audit(deal, "closed", before=before)

        if status == DealStatus.WON:
            from app.modules.onboarding.service import OnboardingService

            OnboardingService(
                self._db, current_user=self._current_user
            ).start_for_won_deal(deal)
        return deal

    def reopen(self, deal_id: uuid.UUID) -> Deal:
        """Put a won or lost deal back in negotiation. Its onboarding stays."""
        deal = self.lock(deal_id)
        if not deal.is_closed:
            raise BadRequestException(
                detail="Only a won or lost deal can be reopened.", field="status"
            )
        before = self._snapshot(deal)
        was = _CLOSED_LABELS[DealStatus(deal.status)]
        self._transition(deal, DealStatus.OPEN)
        deal.stage = DealStage.NEGOTIATION.value
        deal.probability = None
        deal.close_reason = deal.close_note = deal.closed_at = None
        today = reporting_date()
        if deal.expected_close is None or deal.expected_close < today:
            deal.expected_close = today + timedelta(days=REOPENED_CLOSE_DAYS)
        self._db.flush()
        self._record(deal, DealActivityType.STAGE, f"Reopened (was {was})")
        self._audit(deal, "reopened", before=before)
        return deal

    def park(self, deal_id: uuid.UUID, parked_until: date, note: str) -> Deal:
        """Move an open deal to the future pipeline until a later date."""
        if parked_until <= reporting_date():
            raise BadRequestException(
                detail="The re-engage date must be in the future.",
                field="parked_until",
            )
        deal = self.lock(deal_id)
        before = self._snapshot(deal)
        self._transition(deal, DealStatus.PARKED)
        deal.resume_stage = deal.stage
        deal.parked_until = parked_until
        self._set_follow_up(deal, None)
        self._db.flush()
        self._record(
            deal,
            DealActivityType.STAGE,
            f"Moved to the future pipeline until "
            f"{format_document_date(parked_until, '%d %b %Y')} — {note}",
        )
        self._audit(deal, "parked", before=before)
        self._future_pipeline().hold(deal, why=note)
        return deal

    def resume(self, deal_id: uuid.UUID) -> Deal:
        """Bring a parked deal back to the stage it left."""
        deal = self.lock(deal_id)
        if deal.status != DealStatus.PARKED:
            raise BadRequestException(
                detail="Only a parked deal can be resumed.", field="status"
            )
        before = self._snapshot(deal)
        self._transition(deal, DealStatus.OPEN)
        deal.stage = deal.resume_stage or deal.stage
        deal.parked_until = deal.resume_stage = None
        self._db.flush()
        self._record(
            deal, DealActivityType.STAGE, "Moved back from the future pipeline"
        )
        self._audit(deal, "resumed", before=before)
        self._future_pipeline().resumed(deal)
        return deal

    def _future_pipeline(self) -> "NurtureService":
        """Parked deals wait there, beside the planned ones."""
        from app.modules.nurture.service import NurtureService

        return NurtureService(self._db, current_user=self._current_user)

    # History and follow-ups

    def log_activity(self, deal_id: uuid.UUID, data: DealActivityCreate) -> Deal:
        """Add a call, email, meeting or note, and what comes next if sent."""
        deal = self.lock(deal_id)
        day = data.activity_date or reporting_date()
        if day > reporting_date():
            raise BadRequestException(
                detail="Use today or an earlier date.", field="activity_date"
            )
        self._record(deal, DealActivityType(data.type.value), data.note, day)
        if "follow_up" in data.model_fields_set:
            return self._plan_follow_up(deal, data.follow_up)
        return deal

    def plan_follow_up(self, deal_id: uuid.UUID, follow_up: FollowUp | None) -> Deal:
        """Set the next follow-up, or clear it with None."""
        return self._plan_follow_up(self.lock(deal_id), follow_up)

    def _plan_follow_up(self, deal: Deal, follow_up: FollowUp | None) -> Deal:
        if follow_up is not None:
            self._require_open(deal, "plan a follow-up on")
            self._check_follow_up(follow_up)
        before = self._snapshot(deal)
        self._set_follow_up(deal, follow_up)
        if self._snapshot(deal) != before:
            deal.version += 1
            self._db.flush()
            self._audit(deal, "follow_up_changed", before=before)
        return deal

    @staticmethod
    def _check_follow_up(follow_up: FollowUp | None) -> None:
        if follow_up is not None and follow_up.date < reporting_date():
            raise BadRequestException(
                detail="Choose today or a later date for the follow-up.",
                field="follow_up",
            )

    @staticmethod
    def _set_follow_up(deal: Deal, follow_up: FollowUp | None) -> None:
        deal.follow_up_on = follow_up.date if follow_up else None
        deal.follow_up_type = follow_up.type.value if follow_up else None
        deal.follow_up_note = (
            ((follow_up.note or "").strip() or None) if follow_up else None
        )

    def _record(
        self,
        deal: Deal,
        kind: DealActivityType,
        note: str,
        day: date | None = None,
    ) -> DealActivity:
        """Add a line to the history. Through the relationship, so a response
        built in the same request includes it."""
        status = DealStatus(deal.status)
        if status == DealStatus.PARKED:
            label = _PARKED_LABEL
        else:
            label = _CLOSED_LABELS.get(status) or DealStage(deal.stage).label
        activity = DealActivity(
            type=kind.value,
            stage_label=label,
            note=note,
            activity_date=day or reporting_date(),
            author_id=self.actor_id,
        )
        deal.activities.append(activity)
        self._db.flush()
        return activity

    # Read

    def get_by_id(self, deal_id: uuid.UUID) -> Deal:
        deal = self._db.query(Deal).filter(Deal.id == deal_id).first()
        if deal is None:
            raise self._missing(deal_id)
        return deal

    def lock(self, deal_id: uuid.UUID) -> Deal:
        """The deal, locked until the transaction ends."""
        deal = next(iter(lock_rows(self._db, Deal, deal_id)), None)
        if deal is None:
            raise self._missing(deal_id)
        return deal

    @staticmethod
    def _missing(deal_id: uuid.UUID) -> NotFoundException:
        return NotFoundException(
            detail=f"Deal with ID '{deal_id}' not found", resource="deal"
        )

    def list_deals(
        self,
        params: PaginationParams,
        filters: DealFilterParams,
        tab: DealTab = DealTab.ALL,
    ) -> PaginatedResponse[DealSummaryRow]:
        query = self.pipeline_query(filters, tab)
        total = query.count() if params.with_total else None
        rows = query.offset(params.offset).limit(params.fetch_limit).all()
        return PaginatedResponse.create_from_window(
            self.build_rows(rows), params, total=total
        )

    def pipeline_query(
        self, filters: DealFilterParams, tab: DealTab = DealTab.ALL
    ) -> Query:
        """The list and its export: open deals by expected close, then parked
        ones, then closed ones, latest first."""
        query = self._filtered(self._db.query(Deal), filters)
        if tab in _TAB_STATUS:
            query = query.filter(Deal.status == _TAB_STATUS[tab].value)
        return query.order_by(
            case((rules.IS_OPEN, 0), (rules.IS_CLOSED, 2), else_=1),
            case((~rules.IS_CLOSED, Deal.expected_close)).asc().nulls_last(),
            Deal.closed_at.desc().nulls_last(),
            Deal.deal_number.desc(),
        )

    def _filtered(self, query: Query, filters: DealFilterParams) -> Query:
        today = reporting_date()
        if filters.owner_id is not None:
            query = query.filter(Deal.owner_id == filters.owner_id)
        if filters.company_id is not None:
            query = query.filter(Deal.company_id == filters.company_id)
        if filters.currency is not None:
            query = query.filter(Deal.currency == filters.currency)
        if filters.stage is not None:
            # A closed deal keeps the stage it closed from, but is in none.
            query = query.filter(Deal.stage == filters.stage.value, ~rules.IS_CLOSED)
        if filters.close is not None:
            query = query.filter(rules.close_window_filter(filters.close, today))
        if filters.focus is not None:
            query = query.filter(rules.focus_filter(self._db, filters.focus, today))
        clause = build_search_clause(
            filters.search or "", Deal.name, Deal.deal_number, Company.name
        )
        if clause is not None:
            query = query.join(Company, Company.id == Deal.company_id).filter(clause)
        return query

    def summary(self, filters: DealFilterParams) -> DealPipelineSummary:
        """Counts, totals and attention for the deals the filters leave, in one
        currency: the one asked for, else the organisation's."""
        currency = filters.currency or cache.load(self._db).money.reporting_currency
        filters = filters.model_copy(update={"currency": currency})

        status_rows = self._filtered(
            self._db.query(Deal.status, func.count(Deal.id)), filters
        ).group_by(Deal.status)
        counts = {row[0]: row[1] for row in status_rows}
        stages = self.stage_totals(filters)

        today = reporting_date()
        attention = (
            self._filtered(
                self._db.query(
                    *(
                        func.count(Deal.id)
                        .filter(rules.focus_filter(self._db, focus, today))
                        .label(focus.value)
                        for focus in DealFocus
                    )
                ).select_from(Deal),
                filters.model_copy(update={"focus": None}),
            )
            .filter(rules.IS_OPEN)
            .one()
        )
        by_currency = (
            self._filtered(
                self._db.query(Deal.currency, func.count(Deal.id)),
                filters.model_copy(update={"currency": None}),
            )
            .filter(rules.IS_OPEN)
            .group_by(Deal.currency)
            .order_by(Deal.currency)
        )
        return DealPipelineSummary(
            currency=currency,
            all=sum(counts.values()),
            **{status.value: counts.get(status.value, 0) for status in DealStatus},
            open_value=sum((s.value for s in stages), Decimal("0.00")),
            weighted_value=sum((s.weighted_value for s in stages), Decimal("0.00")),
            stages=stages,
            attention=DealAttentionCounts(**attention._mapping),
            open_by_currency={row[0]: row[1] for row in by_currency},
        )

    def stage_totals(self, filters: DealFilterParams) -> list[DealStageTotal]:
        """Open deals added up per stage. ``filters`` must name one currency."""
        rows = (
            self._filtered(
                self._db.query(
                    Deal.stage,
                    func.count(Deal.id),
                    func.sum(Deal.value),
                    func.sum(rules.weighted_value(self._db)),
                ),
                filters,
            )
            .filter(rules.IS_OPEN)
            .group_by(Deal.stage)
        )
        totals = {row[0]: tuple(row[1:]) for row in rows}
        nothing = (0, Decimal("0.00"), Decimal("0.00"))
        return [
            DealStageTotal(
                stage=stage,
                stage_label=stage.label,
                deal_count=count,
                value=value,
                weighted_value=weighted,
            )
            for stage in DealStage
            for count, value, weighted in (totals.get(stage.value, nothing),)
        ]

    # Responses

    def build_rows(self, deals: Iterable[Deal]) -> list[DealSummaryRow]:
        deals = list(deals)
        figures = rules.figures(self._db, deals)
        return [DealSummaryRow(**self._row(deal, figures[deal.id])) for deal in deals]

    def build_response(self, deal: Deal) -> DealResponse:
        self._db.flush()
        figures = rules.figures(self._db, [deal])[deal.id]
        customer = deal.company.customer
        profile = next(
            (
                profile
                for profile in (customer.billing_profiles if customer else ())
                if profile.currency == deal.currency
            ),
            None,
        )
        return DealResponse(
            **self._row(deal, figures),
            description=deal.description,
            activities=[
                DealActivityResponse(
                    id=activity.id,
                    type=DealActivityType(activity.type),
                    stage_label=activity.stage_label,
                    note=activity.note,
                    activity_date=activity.activity_date,
                    author=PersonResponse.of(activity.author)
                    if activity.author
                    else None,
                    created_at=activity.created_at,
                )
                for activity in reversed(_history(deal))
            ],
            has_quotes=self._has_quotes(deal.id),
            billing_profile=DealBillingProfileResponse.model_validate(profile)
            if profile
            else None,
            quotes=self._business_central_quotes(deal),
        )

    def _business_central_quotes(self, deal: Deal) -> list[DealQuoteSummary]:
        """Quotes synced from this deal, or made on it before Sales Desk quotes."""
        quotes = (
            self._db.query(Quote)
            .filter(Quote.deal_id == deal.id)
            .order_by(Quote.created_at.desc())
            .all()
        )
        if not quotes:
            return []

        customer = deal.company.customer
        profile_codes = {
            p.currency: p.code for p in (customer.billing_profiles if customer else ())
        }
        return [
            DealQuoteSummary(
                id=quote.id,
                quote_number=quote.quote_number,
                quote_reference=quote.quote_reference,
                deal_id=quote.deal_id,
                customer_id=quote.customer_id,
                company_name=deal.company.name,
                billing_profile_code=profile_codes.get(quote.currency),
                currency=quote.currency,
                total_due=quote.total_due,
                total_usd_equivalent=usd_equivalent(quote.total_due, quote.currency),
                transaction_date=quote.transaction_date,
                due_date=quote.due_date,
                status=quote.status,
                display_status=QuoteDisplayStatus.from_quote_status(quote.status),
                created_at=quote.created_at,
            )
            for quote in quotes
        ]

    @staticmethod
    def _row(deal: Deal, figures: rules.DealFigures) -> dict[str, Any]:
        history = _history(deal)
        return {
            "id": deal.id,
            "deal_number": deal.deal_number,
            "name": deal.name,
            "company": DealCompany(
                id=deal.company.id,
                name=deal.company.name,
                contact=deal.company.contact,
                customer_id=deal.company.customer_id,
            ),
            "owner": PersonResponse.of(deal.owner),
            "value": deal.value,
            "currency": deal.currency,
            "stage": deal.stage,
            "stage_label": DealStage(deal.stage).label,
            "status": deal.status,
            "probability": figures.probability,
            "probability_override": deal.probability,
            "weighted_value": figures.weighted_value,
            "expected_close": deal.expected_close,
            "close_overdue": figures.close_overdue,
            "follow_up": FollowUpResponse(
                date=deal.follow_up_on,
                type=deal.follow_up_type,
                note=deal.follow_up_note,
                overdue=figures.follow_up_overdue,
            )
            if deal.follow_up_on
            else None,
            "last_activity_on": figures.last_activity_on,
            "last_activity_type": history[-1].type if history else None,
            "idle_days": (reporting_date() - figures.last_activity_on).days,
            "is_stalled": figures.is_stalled,
            "is_high_value": figures.is_high_value,
            "needs_attention": figures.needs_attention,
            "closed_on": figures.closed_on,
            "close_reason": deal.close_reason,
            "close_note": deal.close_note,
            "parked_until": deal.parked_until,
            "resume_stage": deal.resume_stage,
            "created_at": deal.created_at,
            "updated_at": deal.updated_at,
            "version": deal.version,
        }

    # Rules

    def _company(self, company_id: uuid.UUID) -> Company:
        company = self._db.query(Company).filter(Company.id == company_id).first()
        if company is None:
            raise NotFoundException(
                detail=f"Company with ID '{company_id}' not found", resource="company"
            )
        if company.customer is not None and not company.customer.is_active:
            raise BadRequestException(
                detail=f"{company.name} is an inactive customer.", field="company_id"
            )
        return company

    def _has_quotes(self, deal_id: uuid.UUID) -> bool:
        return any(
            self._db.query(model.id).filter(model.deal_id == deal_id).first()
            for model in (SalesQuote, Quote)
        )

    def _check_commercial_lock(self, deal: Deal, changes: dict[str, Any]) -> None:
        """The company and currency stay once anything was quoted or closed."""
        locked = next((f for f in ("company_id", "currency") if f in changes), None)
        if locked is None:
            return
        if deal.is_closed:
            reason = "this deal is closed"
        elif self._has_quotes(deal.id):
            reason = "this deal has quotes"
        else:
            return
        noun = locked.removesuffix("_id")
        raise BadRequestException(
            detail=f"The {noun} is locked because {reason}.", field=locked
        )

    @staticmethod
    def _require_open(deal: Deal, action: str) -> None:
        if not deal.is_open:
            raise BadRequestException(
                detail=f"Cannot {action} a {status_value(deal.status)} deal.",
                field="status",
            )

    def _take_on_currency(self, company: Company, currency: str) -> None:
        """Check the currency is on, and that the company's customer, if it has
        one, can be billed in it."""
        from app.modules.customers.service import CustomerService

        require_enabled(self._db, currency)
        if company.customer is not None:
            CustomerService(
                self._db, current_user=self._current_user
            ).ensure_billing_profile(company.customer, currency)

    def _notify_assigned(
        self, deal: Deal, owner: User, company: str, actor_id: uuid.UUID | None
    ) -> None:
        """Email the new owner of a deal, unless they assigned it to themselves
        or turned the notification off."""
        from app.common.notifications import notify, wants

        if owner.id == actor_id or not wants(
            self._db, owner.id, "notify_deal_assigned"
        ):
            return
        notify(
            self._db,
            owner,
            subject=f"Deal assigned to you: {company}",
            lines=[
                f"You now own {deal.deal_number}, {deal.name}, with {company} "
                f"({deal.currency} {deal.value:,.2f}).",
            ],
            path="/sales-desk/pipeline",
            link_label="Open the pipeline",
        )

    # Audit

    @staticmethod
    def _snapshot(deal: Deal) -> dict[str, Any]:
        values = {name: getattr(deal, name) for name in _AUDITED}
        return {
            name: str(value) if isinstance(value, uuid.UUID | Decimal | date) else value
            for name, value in values.items()
        }

    def _audit(
        self,
        deal: Deal,
        action: str,
        *,
        before: dict[str, Any] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> None:
        """One event holding what changed, or the whole deal when it is new or
        deleted."""
        after: dict[str, Any] | None = self._snapshot(deal)
        if action == "hard_deleted":
            before, after = after, None
        elif before is not None and after is not None:
            changed = [name for name in _AUDITED if after[name] != before[name]]
            before = {name: before[name] for name in changed}
            after = {name: after[name] for name in changed}
        record_audit_event(
            self._db,
            actor_id=actor_id or self.actor_id,
            entity_type="deal",
            entity_id=deal.id,
            action=action,
            before=before,
            after=after,
        )


def _history(deal: Deal) -> list[DealActivity]:
    """The deal's activities, oldest first, whatever order they were added in."""
    return sorted(deal.activities, key=lambda a: (a.activity_date, a.created_at))


def _required(field: str) -> ValidationException:
    noun = field.removesuffix("_id").replace("_", " ")
    return ValidationException(
        detail=f"A deal needs its {noun}.",
        errors=[{"field": field, "message": "Required"}],
    )
