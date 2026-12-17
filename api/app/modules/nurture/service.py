"""The future pipeline: opportunities we will pick up later.

Methods only flush; the request commits. A planned deal is outside the active
pipeline and its totals until it is moved, which opens a deal. A parked deal has
one too, so everything that waits is in one list. That planned deal copies the
deal it holds (:meth:`NurtureService.hold`), and moving it resumes the deal.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, and_, func
from sqlalchemy.orm import Query

from app.common import tenancy
from app.common.audit import record_audit_event
from app.common.database import assert_version, lock_rows
from app.common.dependencies import ensure_module_enabled
from app.common.document_service import ServiceBase
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.search import build_search_clause
from app.constants.enums import ModuleKey, PlannedDealTab, PlannedDealType
from app.modules.companies.models import Company
from app.modules.companies.service import CompanyService
from app.modules.deals.models import Deal
from app.modules.deals.schemas import DealCreate, DealResponse, DealUpdate
from app.modules.deals.service import DealService
from app.modules.members.schemas import PersonResponse
from app.modules.members.service import require_member
from app.modules.nurture.models import PlannedDeal
from app.modules.nurture.schemas import (
    DueState,
    LinkedDeal,
    PlannedDealCompany,
    PlannedDealInput,
    PlannedDealResponse,
    PlannedDealSummary,
    PlannedValue,
)

#: A planned deal is due soon when its engage date is this close.
DUE_SOON_DAYS = 14

#: A deal opened from here is expected to close this many days later.
MOVED_CLOSE_DAYS = 60

IS_WAITING = PlannedDeal.moved_at.is_(None)

_TABS = {
    PlannedDealTab.ALL: IS_WAITING,
    PlannedDealTab.PARKED: and_(
        IS_WAITING, PlannedDeal.type == PlannedDealType.PARKED.value
    ),
    PlannedDealTab.NURTURE: and_(
        IS_WAITING, PlannedDeal.type == PlannedDealType.NURTURE.value
    ),
    PlannedDealTab.MOVED: ~IS_WAITING,
}

_AUDITED = (
    "company_id",
    "title",
    "type",
    "owner_id",
    "engage_on",
    "est_value",
    "currency",
    "why",
    "next_step",
    "deal_id",
    "moved_at",
)


def is_due(today: date, within_days: int = 0) -> ColumnElement[bool]:
    """Waiting, with an engage date that has come or comes within the days."""
    return and_(
        IS_WAITING, PlannedDeal.engage_on <= today + timedelta(days=within_days)
    )


class NurtureService(ServiceBase):
    """Every read and write of planned deals."""

    # Write

    def create(self, data: PlannedDealInput) -> PlannedDeal:
        planned = PlannedDeal(created_by=self.actor_id)
        self._fill(planned, data)
        self._db.add(planned)
        self._db.flush()
        self._audit(planned, "created", after=self._snapshot(planned))
        return planned

    def update(
        self, planned_id: uuid.UUID, data: PlannedDealInput, expected_version: int
    ) -> PlannedDeal:
        planned = self.get_by_id(planned_id)
        # The deal is locked first, as when it is changed itself.
        parked = self._parked_deal(planned)
        assert_version(self._db, PlannedDeal, planned_id, expected_version)
        self._require_waiting(planned, "changed")
        if parked is not None:
            self._check_parked(planned, data)
        before = self._snapshot(planned)
        self._fill(planned, data)
        if parked is not None:
            self._update_parked(parked, data)
        if self._snapshot(planned) == before:
            return planned
        planned.version += 1
        self._db.flush()
        self._db.refresh(planned, ["company", "owner"])
        self._audit_change(planned, "updated", before)
        return planned

    def _fill(self, planned: PlannedDeal, data: PlannedDealInput) -> None:
        company = CompanyService(self._db, current_user=self._current_user).get_by_id(
            data.company_id
        )
        require_member(self._db, data.owner_id)
        for key, value in data.model_dump(exclude={"type", "why", "next_step"}).items():
            setattr(planned, key, value)
        planned.type = data.type.value
        planned.why = (data.why or "").strip() or None
        planned.next_step = (data.next_step or "").strip() or None
        if planned.deal_id is None:
            planned.currency = company.currency

    def _parked_deal(self, planned: PlannedDeal) -> Deal | None:
        """The parked deal it holds, locked."""
        if planned.deal_id is None or planned.moved_at is not None:
            return None
        return self._deals().lock(planned.deal_id)

    @staticmethod
    def _check_parked(planned: PlannedDeal, data: PlannedDealInput) -> None:
        if data.type != PlannedDealType.PARKED or data.company_id != planned.company_id:
            raise BadRequestException(
                detail="This holds a parked deal, so its type and company stay.",
                field="type",
            )
        if data.est_value is None:
            raise BadRequestException(
                detail="A parked deal keeps a value.", field="est_value"
            )

    def _update_parked(self, deal: Deal, data: PlannedDealInput) -> None:
        """Make the same change to the parked deal."""
        deal.parked_until = data.engage_on
        self._deals().update(
            deal.id,
            DealUpdate(name=data.title, owner_id=data.owner_id, value=data.est_value),
            deal.version,
        )

    def delete(self, planned_id: uuid.UUID) -> None:
        planned = self._lock(planned_id)
        self._require_waiting(planned, "deleted")
        if planned.deal_id is not None:
            raise BadRequestException(
                detail="This holds a parked deal. Move it back, or delete the deal.",
                field="deal",
            )
        self._remove(planned)

    def move(self, planned_id: uuid.UUID) -> Deal:
        """Move it to the pipeline: open a deal, or resume the one it holds."""
        organisation_id = tenancy.require_organisation_id(self._db)
        ensure_module_enabled(self._db, organisation_id, ModuleKey.DEALS)
        deals = self._deals()
        parked = self._parked_deal(self.get_by_id(planned_id))
        if parked is not None:
            return deals.resume(parked.id)
        planned = self._lock(planned_id)
        self._require_waiting(planned, "moved")
        if planned.owner_id is None:
            raise BadRequestException(
                detail="Choose who owns it before moving it.", field="owner_id"
            )
        deal = deals.create(
            DealCreate(
                company_id=planned.company_id,
                owner_id=planned.owner_id,
                name=planned.title,
                value=planned.est_value or Decimal("0.00"),
                currency=planned.currency,
                expected_close=reporting_date() + timedelta(days=MOVED_CLOSE_DAYS),
            ),
            user_id=self.actor_id,
            history="Moved from future pipeline"
            + (f" — {planned.why}" if planned.why else ""),
        )
        self._moved(planned, deal)
        return deal

    def _moved(self, planned: PlannedDeal, deal: Deal) -> None:
        before = self._snapshot(planned)
        planned.deal_id = deal.id
        planned.moved_at = datetime.now(UTC)
        planned.version += 1
        self._db.flush()
        self._audit_change(planned, "moved", before)

    # What happens to the deal it is linked to (called by DealService)

    def hold(self, deal: Deal, why: str | None = None) -> None:
        """Copy a parked deal here. A deal parked again keeps its planned deal."""
        planned = self._of(deal)
        new = planned is None
        if planned is None:
            planned = PlannedDeal(created_by=self.actor_id, deal_id=deal.id)
            self._db.add(planned)
        before = None if new else self._snapshot(planned)
        planned.type = PlannedDealType.PARKED.value
        planned.company_id = deal.company_id
        planned.title = deal.name
        planned.owner_id = deal.owner_id
        planned.est_value = deal.value
        planned.currency = deal.currency
        planned.engage_on = deal.parked_until
        planned.moved_at = None
        if why is not None:
            planned.why = why
        if before is None:
            self._db.flush()
            self._audit(planned, "created", after=self._snapshot(planned))
        elif self._snapshot(planned) != before:
            planned.version += 1
            self._db.flush()
            self._audit_change(planned, "updated", before)

    def resumed(self, deal: Deal) -> None:
        """The parked deal is back in the pipeline."""
        planned = self._of(deal)
        if planned is not None:
            self._moved(planned, deal)

    def deal_deleted(self, deal: Deal) -> None:
        """A moved one waits again; one that only held the deal goes with it."""
        planned = self._of(deal)
        if planned is None:
            return
        if planned.moved_at is None:
            self._remove(planned)
            return
        before = self._snapshot(planned)
        planned.deal_id = planned.moved_at = None
        planned.version += 1
        self._db.flush()
        self._audit_change(planned, "returned", before)

    def _of(self, deal: Deal) -> PlannedDeal | None:
        return (
            self._db.query(PlannedDeal).filter(PlannedDeal.deal_id == deal.id).first()
        )

    def _remove(self, planned: PlannedDeal) -> None:
        self._audit(planned, "hard_deleted", before=self._snapshot(planned))
        self._db.delete(planned)
        self._db.flush()

    # Read

    def get_by_id(self, planned_id: uuid.UUID) -> PlannedDeal:
        planned = (
            self._db.query(PlannedDeal).filter(PlannedDeal.id == planned_id).first()
        )
        if planned is None:
            raise self._missing(planned_id)
        return planned

    def list_planned(
        self,
        params: PaginationParams,
        *,
        tab: PlannedDealTab = PlannedDealTab.ALL,
        owner_id: uuid.UUID | None = None,
        company_id: uuid.UUID | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[PlannedDealResponse]:
        """Planned deals, soonest engage date first."""
        query = self._filtered(
            self._db.query(PlannedDeal), owner_id, company_id, search
        ).filter(_TABS[tab])
        total = query.count() if params.with_total else None
        rows = (
            query.order_by(PlannedDeal.engage_on, PlannedDeal.created_at)
            .offset(params.offset)
            .limit(params.fetch_limit)
            .all()
        )
        return PaginatedResponse.create_from_window(
            [self.build_response(row) for row in rows], params, total=total
        )

    def summary(
        self,
        *,
        owner_id: uuid.UUID | None = None,
        company_id: uuid.UUID | None = None,
        search: str | None = None,
    ) -> PlannedDealSummary:
        today = reporting_date()
        count = func.count(PlannedDeal.id)
        row = self._filtered(
            self._db.query(
                *(count.filter(rule).label(tab.value) for tab, rule in _TABS.items()),
                count.filter(is_due(today)).label("due"),
                count.filter(is_due(today, DUE_SOON_DAYS)).label("due_soon"),
            ).select_from(PlannedDeal),
            owner_id,
            company_id,
            search,
        ).one()
        values = (
            self._filtered(
                self._db.query(
                    PlannedDeal.currency,
                    count,
                    func.coalesce(func.sum(PlannedDeal.est_value), Decimal("0.00")),
                ),
                owner_id,
                company_id,
                search,
            )
            .filter(IS_WAITING)
            .group_by(PlannedDeal.currency)
            .order_by(PlannedDeal.currency)
        )
        return PlannedDealSummary(
            **row._mapping,
            values=[
                PlannedValue(currency=currency, count=number, est_value=value)
                for currency, number, value in values
            ],
        )

    @staticmethod
    def _filtered(
        query: Query,
        owner_id: uuid.UUID | None,
        company_id: uuid.UUID | None,
        search: str | None,
    ) -> Query:
        if owner_id is not None:
            query = query.filter(PlannedDeal.owner_id == owner_id)
        if company_id is not None:
            query = query.filter(PlannedDeal.company_id == company_id)
        clause = build_search_clause(
            search or "", PlannedDeal.title, Company.name, PlannedDeal.why
        )
        if clause is not None:
            query = query.join(Company, Company.id == PlannedDeal.company_id).filter(
                clause
            )
        return query

    def build_response(self, planned: PlannedDeal) -> PlannedDealResponse:
        deal = planned.deal
        return PlannedDealResponse(
            id=planned.id,
            company=PlannedDealCompany(
                id=planned.company.id,
                name=planned.company.name,
                contact=planned.company.contact,
            ),
            title=planned.title,
            type=PlannedDealType(planned.type),
            owner=PersonResponse.of(planned.owner) if planned.owner else None,
            engage_on=planned.engage_on,
            due=due_state(planned.engage_on, reporting_date()),
            est_value=planned.est_value,
            currency=planned.currency,
            why=planned.why,
            next_step=planned.next_step,
            is_moved=planned.moved_at is not None,
            moved_at=planned.moved_at,
            deal=LinkedDeal(
                id=deal.id,
                deal_number=deal.deal_number,
                name=deal.name,
                status=deal.status,
            )
            if deal
            else None,
            created_at=planned.created_at,
            updated_at=planned.updated_at,
            version=planned.version,
        )

    def build_moved(self, deal: Deal) -> DealResponse:
        return self._deals().build_response(deal)

    # Rules

    def _deals(self) -> DealService:
        return DealService(self._db, current_user=self._current_user)

    def _lock(self, planned_id: uuid.UUID) -> PlannedDeal:
        planned = next(iter(lock_rows(self._db, PlannedDeal, planned_id)), None)
        if planned is None:
            raise self._missing(planned_id)
        return planned

    @staticmethod
    def _missing(planned_id: uuid.UUID) -> NotFoundException:
        return NotFoundException(
            detail=f"Planned deal with ID '{planned_id}' not found",
            resource="planned_deal",
        )

    @staticmethod
    def _require_waiting(planned: PlannedDeal, action: str) -> None:
        if planned.moved_at is not None:
            raise BadRequestException(
                detail=f"It is in the pipeline already, so it cannot be {action}.",
                field="status",
            )

    # Audit

    @staticmethod
    def _snapshot(planned: PlannedDeal) -> dict[str, Any]:
        values = {name: getattr(planned, name) for name in _AUDITED}
        return {
            name: str(value) if isinstance(value, uuid.UUID | Decimal | date) else value
            for name, value in values.items()
        }

    def _audit_change(
        self, planned: PlannedDeal, action: str, before: dict[str, Any]
    ) -> None:
        after = self._snapshot(planned)
        changed = [name for name in _AUDITED if after[name] != before[name]]
        self._audit(
            planned,
            action,
            before={name: before[name] for name in changed},
            after={name: after[name] for name in changed},
        )

    def _audit(
        self,
        planned: PlannedDeal,
        action: str,
        *,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
    ) -> None:
        record_audit_event(
            self._db,
            actor_id=self.actor_id,
            entity_type="planned_deal",
            entity_id=planned.id,
            action=action,
            before=before,
            after=after,
        )


def due_state(engage_on: date, today: date) -> DueState:
    days = (engage_on - today).days
    if days < 0:
        return DueState(state="overdue", days=days, label="Overdue")
    if days == 0:
        return DueState(state="today", days=0, label="Today")
    return DueState(state="in_days", days=days, label=f"{days}d")
