"""Future pipeline business logic: nurture prospects, engage, due counts.

Atomicity contract

All mutating methods call ``self._db.flush()`` only; the request-scoped
commit is owned by ``CommitOnSuccessRoute`` (``app/common/routing.py``),
which commits before the response is sent — ``get_db()``'s teardown commit
is a safety net only, and rollback-on-exception still lives in
``get_db()``.

Due logic (server-enforced — the UI only renders)

``due_state`` (overdue / today / in_days: N), the ``dot_state`` status dot
and every notification count are computed against the org-local accounting
date boundary via ``common/reporting_time.reporting_date()``. The UI never
does date math.
"""

import logging
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import case, func

from app.common.audit import record_audit_event
from app.common.document_service import ServiceBase
from app.common.exceptions import (
    BadRequestException,
    NotFoundException,
)
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.search import build_search_clause
from app.constants.enums import Currency, DealStatus
from app.modules.companies.models import Company
from app.modules.companies.schemas import CompanyCreate
from app.modules.companies.service import CompanyService
from app.modules.deals.models import Deal
from app.modules.deals.schemas import DealCreate, DealResponse
from app.modules.deals.service import DealService
from app.modules.members.schemas import PersonResponse
from app.modules.members.service import require_member
from app.modules.nurture.models import NurtureProspect
from app.modules.nurture.schemas import (
    NurtureDueState,
    NurtureEngageRequest,
    NurtureNotificationCounts,
    NurtureProspectCreate,
    NurtureProspectResponse,
    NurtureSummary,
)

logger = logging.getLogger(__name__)

#: Server-side default for a missing engage-by date (the UI prefills +90d).
DEFAULT_ENGAGE_IN_DAYS = 90

#: Days ahead counted as "upcoming" on the notification bell (#45).
UPCOMING_WINDOW_DAYS = 14

#: A deal opened from here is expected to close this many days later.
ENGAGED_CLOSE_DAYS = 60

#: Name of a deal opened without one.
_DEFAULT_DEAL_NAME = "New opportunity"


class NurtureService(ServiceBase):
    """Service layer for the Sales Desk future pipeline."""

    # CREATE

    def create(
        self, data: NurtureProspectCreate, user_id: uuid.UUID | None = None
    ) -> NurtureProspect:
        """Create a planned prospect ('+ Add planned deal')."""
        if data.owner_id is not None:
            require_member(self._db, data.owner_id)

        engage_on = data.engage_on or reporting_date() + timedelta(
            days=DEFAULT_ENGAGE_IN_DAYS
        )

        prospect = NurtureProspect(
            owner_id=data.owner_id,
            company_name=data.company.strip(),
            contact=(data.contact or "").strip() or None,
            note=(data.note or "").strip() or None,
            engage_on=engage_on,
            est_annual_value=data.est_arr,
            created_by=user_id,
        )
        self._db.add(prospect)
        self._db.flush()

        record_audit_event(
            self._db,
            actor_id=user_id,
            entity_type="nurture_prospect",
            entity_id=prospect.id,
            action="created",
            after=self._snapshot(prospect),
        )

        logger.info(
            "Created nurture prospect",
            extra={
                "prospect_id": str(prospect.id),
                "company": prospect.company_name,
                "engage_on": prospect.engage_on.isoformat(),
                "created_by": str(user_id) if user_id else None,
            },
        )
        return prospect

    # READ

    def get_by_id(self, prospect_id: uuid.UUID) -> NurtureProspect:
        """Retrieve a prospect by ID or raise 404."""
        prospect = (
            self._db.query(NurtureProspect)
            .filter(NurtureProspect.id == prospect_id)
            .first()
        )
        if not prospect:
            raise NotFoundException(
                detail=f"Nurture prospect with ID '{prospect_id}' not found",
                resource="nurture_prospect",
            )
        return prospect

    def list_prospects(
        self,
        params: PaginationParams,
        search: str | None = None,
        owner_id: uuid.UUID | None = None,
    ) -> PaginatedResponse[NurtureProspectResponse]:
        """List prospects soonest-due first, with search + owner filters."""
        query = self._apply_filters(self._db.query(NurtureProspect), search, owner_id)

        total = query.count() if params.with_total else None

        rows = (
            query.order_by(
                NurtureProspect.engage_on,
                NurtureProspect.created_at,
            )
            .offset(params.offset)
            .limit(params.fetch_limit)
            .all()
        )

        today = reporting_date()
        items = [self.build_response(p, today=today) for p in rows]
        return PaginatedResponse.create_from_window(items, params, total=total)

    def get_summary(
        self,
        search: str | None = None,
        owner_id: uuid.UUID | None = None,
    ) -> NurtureSummary:
        """Header aggregates: count, total est. ARR and due-now count.

        Computed over the same filtered set as the list so the header
        ("Nurture list — 4 companies · est. $67,020 potential ARR",
        "1 due now") always matches the rows below it.
        """
        today = reporting_date()
        query = self._apply_filters(self._db.query(NurtureProspect), search, owner_id)
        row = query.with_entities(
            func.count(NurtureProspect.id),
            func.coalesce(func.sum(NurtureProspect.est_annual_value), 0),
            func.coalesce(
                func.sum(case((NurtureProspect.engage_on <= today, 1), else_=0)),
                0,
            ),
        ).one()
        return NurtureSummary(count=row[0], total_est_arr=row[1], due_now=row[2])

    def get_notification_counts(self) -> NurtureNotificationCounts:
        """Due counts feeding the sidebar badge / notification bell (#45).

        - due nurture: ``engage_on <= today`` (org-local boundary);
        - upcoming nurture: due within the next ``UPCOMING_WINDOW_DAYS``
          days (exclusive of today — those are already due);
        - due parked: parked deals whose ``parked_until`` has arrived.
        """
        today = reporting_date()
        upcoming_cutoff = today + timedelta(days=UPCOMING_WINDOW_DAYS)

        due_nurture = (
            self._db.query(func.count(NurtureProspect.id))
            .filter(NurtureProspect.engage_on <= today)
            .scalar()
        )
        upcoming_nurture = (
            self._db.query(func.count(NurtureProspect.id))
            .filter(
                NurtureProspect.engage_on > today,
                NurtureProspect.engage_on <= upcoming_cutoff,
            )
            .scalar()
        )
        due_parked = (
            self._db.query(func.count(Deal.id))
            .filter(
                Deal.status == DealStatus.PARKED.value,
                Deal.parked_until <= today,
            )
            .scalar()
        )
        return NurtureNotificationCounts(
            due_nurture=due_nurture or 0,
            upcoming_nurture=upcoming_nurture or 0,
            due_parked=due_parked or 0,
        )

    def _apply_filters(self, query, search: str | None, owner_id: uuid.UUID | None):
        """Shared list/summary filters (single source of truth)."""
        if owner_id:
            query = query.filter(NurtureProspect.owner_id == owner_id)
        clause = build_search_clause(
            search or "",
            NurtureProspect.company_name,
            NurtureProspect.contact,
        )
        if clause is not None:
            query = query.filter(clause)
        return query

    # ENGAGE

    def engage(self, prospect_id: uuid.UUID, data: NurtureEngageRequest) -> Deal:
        """Open a deal with the prospect's company and remove the prospect."""
        prospect = self.get_by_id(prospect_id)
        owner_id = data.owner_id or prospect.owner_id
        if owner_id is None:
            raise BadRequestException(
                detail=(
                    "An owner is required to engage — assign one on the "
                    "prospect or pass owner_id."
                ),
                field="owner_id",
            )

        snapshot = self._snapshot(prospect)
        company = self._company_for(prospect, data)
        currency = data.currency or company.currency
        value = data.value
        if value is None and prospect.est_annual_value is not None:
            # The estimate is in dollars; it is never relabelled or converted.
            if currency != Currency.USD:
                raise BadRequestException(
                    detail=(
                        f"The estimate is in USD. Give the value in {currency}, "
                        "or open the deal in USD."
                    ),
                    field="value",
                )
            value = prospect.est_annual_value

        note = (data.note or prospect.note or "").strip()
        history = "Moved from future pipeline" + (f" — {note}" if note else "")
        deal = DealService(self._db, current_user=self._current_user).create(
            DealCreate(
                company_id=company.id,
                owner_id=owner_id,
                name=data.name or _DEFAULT_DEAL_NAME,
                value=value or 0,
                currency=currency,
                expected_close=data.expected_close
                or reporting_date() + timedelta(days=ENGAGED_CLOSE_DAYS),
            ),
            user_id=self.actor_id,
            history=history,
        )
        self._db.delete(prospect)
        self._db.flush()
        record_audit_event(
            self._db,
            actor_id=self.actor_id,
            entity_type="nurture_prospect",
            entity_id=prospect_id,
            action="engaged",
            before=snapshot,
            after={"company_id": str(company.id), "deal_id": str(deal.id)},
        )
        return deal

    def _company_for(
        self, prospect: NurtureProspect, data: NurtureEngageRequest
    ) -> Company:
        """The company sent, else the one with the prospect's name, else a new
        one that starts in dollars when the estimate is."""
        companies = CompanyService(self._db, current_user=self._current_user)
        if data.company_id is not None:
            return companies.get_by_id(data.company_id)
        existing = (
            self._db.query(Company)
            .filter(func.lower(Company.name) == prospect.company_name.strip().lower())
            .first()
        )
        return existing or companies.create(
            CompanyCreate(
                name=prospect.company_name,
                contact=prospect.contact,
                owner_id=prospect.owner_id,
                currency=data.currency or Currency.USD,
            )
        )

    def build_deal_response(self, deal: Deal) -> DealResponse:
        """Serialize the engage-created deal via the deals service.

        The engage endpoint returns the deal exactly as the pipeline
        consumes it, so the UI can navigate straight to it.
        """
        deal_service = DealService(self._db, current_user=self._current_user)
        return deal_service.build_response(deal)

    # DELETE

    def delete(self, prospect_id: uuid.UUID) -> None:
        """Remove a prospect without engaging it."""
        prospect = self.get_by_id(prospect_id)
        record_audit_event(
            self._db,
            actor_id=self.actor_id,
            entity_type="nurture_prospect",
            entity_id=prospect.id,
            action="hard_deleted",
            before=self._snapshot(prospect),
        )
        self._db.delete(prospect)
        self._db.flush()

    # RESPONSE BUILDING (server-computed derived fields)

    def build_response(
        self, prospect: NurtureProspect, today: date | None = None
    ) -> NurtureProspectResponse:
        """Serialize a prospect exactly as the screens consume it."""
        today = today or reporting_date()
        return NurtureProspectResponse(
            id=prospect.id,
            company=prospect.company_name,
            contact=prospect.contact,
            note=prospect.note,
            engage_on=prospect.engage_on,
            est_arr=prospect.est_annual_value,
            owner=PersonResponse.of(prospect.owner) if prospect.owner else None,
            due_state=self.compute_due_state(prospect.engage_on, today),
            dot_state="due" if prospect.engage_on <= today else "planned",
            created_at=prospect.created_at,
            updated_at=prospect.updated_at,
        )

    @staticmethod
    def compute_due_state(engage_on: date, today: date) -> NurtureDueState:
        """The due badge against the org-local date boundary.

        overdue (< today) / today (== today) / in_days: N (> today), with
        the chip label rendered verbatim ("Overdue" / "Today" / "45d").
        """
        if engage_on < today:
            return NurtureDueState(state="overdue", in_days=None, label="Overdue")
        if engage_on == today:
            return NurtureDueState(state="today", in_days=None, label="Today")
        days = (engage_on - today).days
        return NurtureDueState(state="in_days", in_days=days, label=f"{days}d")

    # INTERNALS

    @staticmethod
    def _snapshot(prospect: NurtureProspect) -> dict[str, Any]:
        """Serialisable audit snapshot of a prospect's state."""
        return {
            "owner_id": str(prospect.owner_id) if prospect.owner_id else None,
            "company_name": prospect.company_name,
            "contact": prospect.contact,
            "note": prospect.note,
            "engage_on": prospect.engage_on.isoformat(),
            "est_annual_value": (
                str(prospect.est_annual_value)
                if prospect.est_annual_value is not None
                else None
            ),
        }
