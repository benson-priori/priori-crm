"""SQL behind the Sales Desk dashboard and its notification counts.

Reads only. What a deal is worth and when it closed come from
:mod:`app.modules.deals.rules`, which the pipeline uses too.
"""

import uuid
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Row, and_, exists, func, or_, select
from sqlalchemy.orm import Query, Session

from app.constants.enums import DealActivityType
from app.modules.auth.models import User
from app.modules.companies.models import Company
from app.modules.customers.models import CustomerBillingProfile
from app.modules.deals import rules
from app.modules.deals.models import Deal, DealActivity
from app.modules.deals.schemas import DealFilterParams
from app.modules.members.models import OrganisationMembership
from app.modules.nurture.models import PlannedDeal
from app.modules.nurture.service import DUE_SOON_DAYS, is_due

_LOGGED_BY_PEOPLE = ("call", "email", "meeting", "note")

_COUNT = func.count(Deal.id)
_VALUE = func.coalesce(func.sum(Deal.value), Decimal("0.00"))


def in_scope(filters: DealFilterParams) -> ColumnElement[bool]:
    """The deals one dashboard is about: one currency, maybe one rep or company."""
    rules_ = [Deal.currency == filters.currency]
    if filters.owner_id is not None:
        rules_.append(Deal.owner_id == filters.owner_id)
    if filters.company_id is not None:
        rules_.append(Deal.company_id == filters.company_id)
    return and_(*rules_)


class SalesDeskRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # Dashboard

    def closed_in(
        self, filters: DealFilterParams, start: date, end: date
    ) -> list[Row[Any]]:
        """(owner, status, lost reason, count, value) of deals closed from
        ``start`` up to, not including, ``end``."""
        return (
            self.db.query(Deal.owner_id, Deal.status, Deal.close_reason, _COUNT, _VALUE)
            .filter(in_scope(filters), rules.closed_between(start, end))
            .group_by(Deal.owner_id, Deal.status, Deal.close_reason)
            .all()
        )

    def bookings(
        self, filters: DealFilterParams, start: date, end: date
    ) -> list[Row[Any]]:
        """(year, month, status, value) of deals closed in those months."""
        year = func.extract("year", rules.closed_on())
        month = func.extract("month", rules.closed_on())
        return (
            self.db.query(year, month, Deal.status, _VALUE)
            .filter(in_scope(filters), rules.closed_between(start, end))
            .group_by(year, month, Deal.status)
            .all()
        )

    def open_by_owner(self, filters: DealFilterParams) -> list[Row[Any]]:
        return (
            self.db.query(
                Deal.owner_id,
                _COUNT,
                _VALUE,
                func.coalesce(func.sum(rules.weighted_value(self.db)), Decimal("0.00")),
            )
            .filter(in_scope(filters), rules.IS_OPEN)
            .group_by(Deal.owner_id)
            .all()
        )

    def open_in_other_currencies(self, filters: DealFilterParams) -> dict[str, int]:
        query = self.db.query(Deal.currency, _COUNT).filter(
            rules.IS_OPEN, Deal.currency != filters.currency
        )
        if filters.owner_id is not None:
            query = query.filter(Deal.owner_id == filters.owner_id)
        if filters.company_id is not None:
            query = query.filter(Deal.company_id == filters.company_id)
        rows = query.group_by(Deal.currency).order_by(Deal.currency)
        return {row[0]: row[1] for row in rows}

    def follow_ups(
        self, filters: DealFilterParams, until: date, limit: int
    ) -> list[Deal]:
        return (
            self.db.query(Deal)
            .filter(in_scope(filters), rules.IS_OPEN, Deal.follow_up_on <= until)
            .order_by(Deal.follow_up_on, Deal.deal_number)
            .limit(limit)
            .all()
        )

    def updates(self, *only: ColumnElement[bool]) -> Query[DealActivity]:
        """What happened on the deals, the latest first."""
        return (
            self.db.query(DealActivity)
            .join(Deal, Deal.id == DealActivity.deal_id)
            .filter(*only)
            .order_by(
                DealActivity.activity_date.desc(),
                DealActivity.created_at.desc(),
                DealActivity.id,
            )
        )

    def recent_updates(
        self, filters: DealFilterParams, limit: int
    ) -> list[DealActivity]:
        return self.updates(in_scope(filters)).limit(limit).all()

    def activity_counts(self, filters: DealFilterParams, since: date) -> dict[str, int]:
        """Calls, emails, meetings and notes people logged since that day."""
        rows = (
            self.db.query(DealActivity.type, func.count(DealActivity.id))
            .join(Deal, Deal.id == DealActivity.deal_id)
            .filter(
                in_scope(filters),
                DealActivity.activity_date >= since,
                DealActivity.type.in_(_LOGGED_BY_PEOPLE),
            )
            .group_by(DealActivity.type)
        )
        return {DealActivityType(row[0]).value: row[1] for row in rows}

    def reps(
        self, owner_id: uuid.UUID | None, with_quota: Iterable[uuid.UUID]
    ) -> list[User]:
        """Who owns a deal, and the members who have a quota of their own."""
        # Users belong to no organisation, so each subquery selects from a
        # table that does: that is what keeps this to the one in scope.
        has_quota = and_(
            User.id.in_(list(with_quota)),
            User.id.in_(select(OrganisationMembership.user_id)),
        )
        query = self.db.query(User).filter(
            or_(User.id.in_(select(Deal.owner_id)), has_quota)
        )
        if owner_id is not None:
            query = query.filter(User.id == owner_id)
        return query.order_by(User.first_name, User.last_name, User.id).all()

    # Notifications

    def unsynced_companies_count(self, owner_id: uuid.UUID | None = None) -> int:
        """Companies whose customer has a billing profile not synced yet."""
        query = self.db.query(func.count(Company.id)).filter(
            exists().where(
                CustomerBillingProfile.customer_id == Company.customer_id,
                CustomerBillingProfile.synced.is_(False),
            )
        )
        if owner_id:
            query = query.filter(Company.owner_id == owner_id)
        return query.scalar() or 0

    def planned_due_counts(
        self, today: date, owner_id: uuid.UUID | None = None
    ) -> tuple[int, int]:
        """Planned deals that are due, and those due in the days after today."""
        count = func.count(PlannedDeal.id)
        query = self.db.query(
            count.filter(is_due(today)),
            count.filter(is_due(today, DUE_SOON_DAYS), PlannedDeal.engage_on > today),
        )
        if owner_id:
            query = query.filter(PlannedDeal.owner_id == owner_id)
        return tuple(query.one())

    def stalled_deals_count(
        self, today: date, owner_id: uuid.UUID | None = None
    ) -> int:
        """Open deals nobody touched for a while (the pipeline's own rule)."""
        query = self.db.query(func.count(Deal.id)).filter(rules.is_stalled(today))
        if owner_id:
            query = query.filter(Deal.owner_id == owner_id)
        return query.scalar() or 0


def days_ago(today: date, days: int) -> date:
    """First day of the ``days`` days that end today."""
    return today - timedelta(days=days - 1)
