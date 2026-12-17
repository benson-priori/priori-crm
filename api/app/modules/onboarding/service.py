"""Sales Desk onboardings: the checklist that gets a new customer live.

Methods only flush; the request commits. Tasks are copied from the settings
checklist when an onboarding starts, so a later change there leaves it alone.
A company has one active onboarding at a time, kept by locking the company.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, and_, case, exists, func
from sqlalchemy.orm import Query

from app.common.audit import record_audit_event
from app.common.database import assert_version, lock_rows
from app.common.document_service import ServiceBase
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.search import build_search_clause
from app.constants.enums import DealStatus, OnboardingStatus, OnboardingTab
from app.modules.companies.models import Company
from app.modules.companies.service import CompanyService
from app.modules.deals.models import Deal
from app.modules.members.schemas import PersonResponse
from app.modules.members.service import require_member
from app.modules.onboarding.models import Onboarding, OnboardingTask
from app.modules.onboarding.schemas import (
    OnboardingCompany,
    OnboardingDeal,
    OnboardingResponse,
    OnboardingStart,
    OnboardingSummary,
    OnboardingTaskResponse,
    OnboardingTaskUpdate,
    OnboardingUpdate,
)
from app.modules.settings import cache
from app.modules.statements.schemas import percent_of

#: Days from the start to the go-live date when none is given.
TARGET_AFTER_DAYS = 30

IS_ACTIVE = Onboarding.completed_at.is_(None)

_AUDITED = ("company_id", "deal_id", "owner_id", "start_on", "target_on", "notes")


def _has_waiting_task() -> ColumnElement[bool]:
    return exists().where(
        OnboardingTask.onboarding_id == Onboarding.id, OnboardingTask.waiting
    )


_TABS = {
    OnboardingTab.ACTIVE: lambda: IS_ACTIVE,
    OnboardingTab.WAITING: lambda: and_(IS_ACTIVE, _has_waiting_task()),
    OnboardingTab.DONE: lambda: ~IS_ACTIVE,
}


class OnboardingService(ServiceBase):
    """Every read and write of onboardings."""

    # Start

    def start(self, data: OnboardingStart) -> Onboarding:
        """Start one by hand, for the company's latest won deal if it has one."""
        company = self._companies().lock(data.company_id)
        require_member(self._db, data.owner_id)
        self._require_none_active(company.id)
        deal = (
            self._db.query(Deal)
            .filter(Deal.company_id == company.id, Deal.status == DealStatus.WON.value)
            .order_by(Deal.closed_at.desc(), Deal.id)
            .first()
        )
        return self._start(
            company.id, data.owner_id, deal, data.start_on, data.target_on
        )

    def start_for_won_deal(self, deal: Deal) -> Onboarding | None:
        """Start the onboarding of a deal being won, in the same transaction,
        unless the company has one under way."""
        # Two deals of a company won at once must not start two.
        self._companies().lock(deal.company_id)
        if self._active_of(deal.company_id) is not None:
            return None
        return self._start(deal.company_id, deal.owner_id, deal)

    def _start(
        self,
        company_id: uuid.UUID,
        owner_id: uuid.UUID,
        deal: Deal | None,
        start_on: date | None = None,
        target_on: date | None = None,
    ) -> Onboarding:
        start_on = start_on or reporting_date()
        target_on = target_on or start_on + timedelta(days=TARGET_AFTER_DAYS)
        _check_dates(start_on, target_on)
        checklist = cache.load(self._db).sales_desk
        onboarding = Onboarding(
            company_id=company_id,
            deal_id=deal.id if deal else None,
            owner_id=owner_id,
            start_on=start_on,
            target_on=target_on,
            template_version=checklist.onboarding_template_version,
            tasks=[
                OnboardingTask(position=position, label=label)
                for position, label in enumerate(checklist.onboarding_tasks, start=1)
            ],
        )
        self._db.add(onboarding)
        self._db.flush()
        self._audit(onboarding, "created", after=self._snapshot(onboarding))
        return onboarding

    # Change

    def update(
        self, onboarding_id: uuid.UUID, data: OnboardingUpdate, expected_version: int
    ) -> Onboarding:
        onboarding = self.get_by_id(onboarding_id)
        assert_version(self._db, Onboarding, onboarding_id, expected_version)
        changes = data.model_dump(exclude_unset=True)
        if "notes" in changes:
            changes["notes"] = (changes["notes"] or "").strip() or None
        changes = {k: v for k, v in changes.items() if v != getattr(onboarding, k)}
        for required in ("owner_id", "start_on", "target_on"):
            if required in changes and changes[required] is None:
                raise BadRequestException(
                    detail="An onboarding needs an owner, a start and a go-live date.",
                    field=required,
                )
        if not changes:
            return onboarding
        if "owner_id" in changes:
            require_member(self._db, changes["owner_id"])
        if "start_on" in changes or "target_on" in changes:
            _check_dates(
                changes.get("start_on", onboarding.start_on),
                changes.get("target_on", onboarding.target_on),
            )
        before = self._snapshot(onboarding)
        for key, value in changes.items():
            setattr(onboarding, key, value)
        onboarding.version += 1
        self._db.flush()
        self._db.refresh(onboarding, ["owner"])
        after = self._snapshot(onboarding)
        self._audit(
            onboarding,
            "updated",
            before={key: before[key] for key in changes},
            after={key: after[key] for key in changes},
        )
        return onboarding

    def complete(self, onboarding_id: uuid.UUID) -> Onboarding:
        """Close an onboarding whose tasks are all done."""
        onboarding = self._lock_active(onboarding_id)
        still_open = sum(not task.done for task in onboarding.tasks)
        if still_open:
            raise BadRequestException(
                detail=f"Finish the open tasks first ({still_open} left).",
                field="tasks",
            )
        onboarding.completed_at = datetime.now(UTC)
        return self._closed_or_reopened(onboarding, "completed")

    def reopen(self, onboarding_id: uuid.UUID) -> Onboarding:
        company_id = self.get_by_id(onboarding_id).company_id
        self._companies().lock(company_id)
        onboarding = self._lock(onboarding_id)
        if onboarding.completed_at is None:
            raise BadRequestException(
                detail="This onboarding is not complete.", field="status"
            )
        self._require_none_active(company_id)
        onboarding.completed_at = None
        return self._closed_or_reopened(onboarding, "reopened")

    def _closed_or_reopened(self, onboarding: Onboarding, action: str) -> Onboarding:
        onboarding.version += 1
        self._db.flush()
        self._audit(onboarding, action)
        return onboarding

    # Tasks

    def add_task(self, onboarding_id: uuid.UUID, label: str) -> Onboarding:
        onboarding = self._lock_active(onboarding_id)
        task = OnboardingTask(
            position=max((t.position for t in onboarding.tasks), default=0) + 1,
            label=label,
        )
        onboarding.tasks.append(task)
        self._db.flush()
        self._audit(onboarding, "task_added", after=_task_state(task))
        return onboarding

    def update_task(
        self, onboarding_id: uuid.UUID, task_id: uuid.UUID, data: OnboardingTaskUpdate
    ) -> Onboarding:
        onboarding = self._lock_active(onboarding_id)
        task = self._task(onboarding, task_id)
        before = _task_state(task)
        if data.label is not None:
            task.label = data.label
        if "note" in data.model_fields_set:
            task.note = (data.note or "").strip() or None
        if data.waiting is not None:
            task.waiting = data.waiting
        if data.done is not None and data.done != task.done:
            task.done = data.done
            task.completed_at = datetime.now(UTC) if data.done else None
        if task.done:
            task.waiting = False
        after = _task_state(task)
        if after != before:
            self._db.flush()
            self._audit(onboarding, "task_changed", before=before, after=after)
        return onboarding

    def remove_task(self, onboarding_id: uuid.UUID, task_id: uuid.UUID) -> Onboarding:
        onboarding = self._lock_active(onboarding_id)
        task = self._task(onboarding, task_id)
        if len(onboarding.tasks) == 1:
            raise BadRequestException(detail="Keep at least one task.", field="tasks")
        onboarding.tasks.remove(task)
        self._db.flush()
        self._audit(onboarding, "task_removed", before=_task_state(task))
        return onboarding

    @staticmethod
    def _task(onboarding: Onboarding, task_id: uuid.UUID) -> OnboardingTask:
        task = next((t for t in onboarding.tasks if t.id == task_id), None)
        if task is None:
            raise NotFoundException(
                detail=f"Task with ID '{task_id}' not found",
                resource="onboarding_task",
            )
        return task

    # Read

    def get_by_id(self, onboarding_id: uuid.UUID) -> Onboarding:
        onboarding = (
            self._db.query(Onboarding).filter(Onboarding.id == onboarding_id).first()
        )
        if onboarding is None:
            raise self._missing(onboarding_id)
        return onboarding

    def list_onboardings(
        self,
        params: PaginationParams,
        *,
        tab: OnboardingTab = OnboardingTab.ALL,
        owner_id: uuid.UUID | None = None,
        company_id: uuid.UUID | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[OnboardingResponse]:
        query = self._filtered(self._db.query(Onboarding), owner_id, company_id, search)
        if tab in _TABS:
            query = query.filter(_TABS[tab]())
        total = query.count() if params.with_total else None
        rows = (
            query.order_by(
                case((IS_ACTIVE, 0), else_=1),
                case((IS_ACTIVE, Onboarding.target_on)).asc().nulls_last(),
                Onboarding.completed_at.desc(),
                Onboarding.created_at.desc(),
            )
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
    ) -> OnboardingSummary:
        count = func.count(Onboarding.id)
        row = self._filtered(
            self._db.query(
                *(count.filter(rule()).label(tab.value) for tab, rule in _TABS.items()),
                count.label("all"),
                count.filter(IS_ACTIVE, Onboarding.target_on < reporting_date()).label(
                    "late"
                ),
            ).select_from(Onboarding),
            owner_id,
            company_id,
            search,
        ).one()
        tasks = (
            self._filtered(
                self._db.query(
                    func.count(OnboardingTask.id).filter(~OnboardingTask.done),
                    func.count(OnboardingTask.id).filter(OnboardingTask.waiting),
                )
                .select_from(Onboarding)
                .join(OnboardingTask, OnboardingTask.onboarding_id == Onboarding.id),
                owner_id,
                company_id,
                search,
            )
            .filter(IS_ACTIVE)
            .one()
        )
        return OnboardingSummary(
            **row._mapping, open_tasks=tasks[0], waiting_tasks=tasks[1]
        )

    @staticmethod
    def _filtered(
        query: Query,
        owner_id: uuid.UUID | None,
        company_id: uuid.UUID | None,
        search: str | None,
    ) -> Query:
        if owner_id is not None:
            query = query.filter(Onboarding.owner_id == owner_id)
        if company_id is not None:
            query = query.filter(Onboarding.company_id == company_id)
        clause = build_search_clause(search or "", Company.name, Deal.name)
        if clause is not None:
            query = (
                query.join(Company, Company.id == Onboarding.company_id)
                .outerjoin(Deal, Deal.id == Onboarding.deal_id)
                .filter(clause)
            )
        return query

    def build_response(self, onboarding: Onboarding) -> OnboardingResponse:
        tasks = sorted(onboarding.tasks, key=lambda task: task.position)
        done = sum(task.done for task in tasks)
        waiting = sum(task.waiting for task in tasks)
        active = onboarding.completed_at is None
        deal = onboarding.deal
        return OnboardingResponse(
            id=onboarding.id,
            company=OnboardingCompany(
                id=onboarding.company.id,
                name=onboarding.company.name,
                contact=onboarding.company.contact,
            ),
            deal=OnboardingDeal(
                id=deal.id, deal_number=deal.deal_number, name=deal.name
            )
            if deal
            else None,
            owner=PersonResponse.of(onboarding.owner),
            status=_status(active, done, waiting),
            start_on=onboarding.start_on,
            target_on=onboarding.target_on,
            is_late=active
            and onboarding.target_on is not None
            and onboarding.target_on < reporting_date(),
            tasks=[OnboardingTaskResponse.model_validate(task) for task in tasks],
            tasks_total=len(tasks),
            tasks_done=done,
            tasks_waiting=waiting,
            percent_done=percent_of(Decimal(done), Decimal(len(tasks))) or 0,
            can_complete=active and done == len(tasks),
            notes=onboarding.notes,
            template_version=onboarding.template_version,
            completed_at=onboarding.completed_at,
            created_at=onboarding.created_at,
            updated_at=onboarding.updated_at,
            version=onboarding.version,
        )

    # Rules

    def _companies(self) -> CompanyService:
        return CompanyService(self._db, current_user=self._current_user)

    def _active_of(self, company_id: uuid.UUID) -> uuid.UUID | None:
        return (
            self._db.query(Onboarding.id)
            .filter(Onboarding.company_id == company_id, IS_ACTIVE)
            .limit(1)
            .scalar()
        )

    def _require_none_active(self, company_id: uuid.UUID) -> None:
        if self._active_of(company_id) is not None:
            raise BadRequestException(
                detail="This company already has an onboarding under way.",
                field="company_id",
            )

    def _lock(self, onboarding_id: uuid.UUID) -> Onboarding:
        onboarding = next(iter(lock_rows(self._db, Onboarding, onboarding_id)), None)
        if onboarding is None:
            raise self._missing(onboarding_id)
        return onboarding

    def _lock_active(self, onboarding_id: uuid.UUID) -> Onboarding:
        onboarding = self._lock(onboarding_id)
        if onboarding.completed_at is not None:
            raise BadRequestException(
                detail="This onboarding is complete. Reopen it to change it.",
                field="status",
            )
        return onboarding

    @staticmethod
    def _missing(onboarding_id: uuid.UUID) -> NotFoundException:
        return NotFoundException(
            detail=f"Onboarding with ID '{onboarding_id}' not found",
            resource="onboarding",
        )

    # Audit

    @staticmethod
    def _snapshot(onboarding: Onboarding) -> dict[str, Any]:
        values = {name: getattr(onboarding, name) for name in _AUDITED}
        return {
            name: str(value) if isinstance(value, uuid.UUID | date) else value
            for name, value in values.items()
        }

    def _audit(
        self,
        onboarding: Onboarding,
        action: str,
        *,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
    ) -> None:
        record_audit_event(
            self._db,
            actor_id=self.actor_id,
            entity_type="onboarding",
            entity_id=onboarding.id,
            action=action,
            before=before,
            after=after,
        )


def _check_dates(start_on: date, target_on: date | None) -> None:
    if target_on is not None and target_on < start_on:
        raise BadRequestException(
            detail="The go-live date must be on or after the start.",
            field="target_on",
        )


def _status(active: bool, done: int, waiting: int) -> OnboardingStatus:
    if not active:
        return OnboardingStatus.DONE
    if waiting:
        return OnboardingStatus.WAITING
    return OnboardingStatus.IN_PROGRESS if done else OnboardingStatus.NOT_STARTED


def _task_state(task: OnboardingTask) -> dict[str, Any]:
    return {
        "task_id": str(task.id),
        "label": task.label,
        "done": task.done,
        "waiting": task.waiting,
        "note": task.note,
    }
