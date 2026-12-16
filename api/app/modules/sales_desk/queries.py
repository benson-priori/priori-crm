"""Read-side SQL for the Sales Desk analytics module (issue #45).

All methods are pure reads executed on the caller's session — under the
sales-desk dependency that session sits in ONE read-only REPEATABLE READ
transaction (PostgreSQL), so every number in a response comes from the same
snapshot.

Aggregation strategy: deals are a low-cardinality workspace (a desk's
pipeline, not a ledger), and the derived per-deal values (age/idle days,
weighted value) need the org-local date and Decimal FX conversions that live
in Python. The repository therefore returns slim per-deal rows (scalars
only, no ORM entities) and the service folds them — mirroring how the deal
list itself derives these values, so the two surfaces cannot disagree.
"""

import uuid
from datetime import datetime

from sqlalchemy import exists, func
from sqlalchemy.orm import Session

from app.constants.enums import DealStatus
from app.modules.auth.models import User
from app.modules.companies.models import Company
from app.modules.customers.models import CustomerBillingProfile
from app.modules.deals import rules
from app.modules.deals.models import Deal
from app.modules.nurture.models import NurtureProspect


class SalesDeskRepository:
    """Read-only queries for dashboard, notifications and pipeline overview."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # Deals

    def open_deal_rows(self, owner_id: uuid.UUID | None = None):
        """(id, owner_id, stage, value, currency) of every open deal."""
        query = self.db.query(
            Deal.id,
            Deal.owner_id,
            Deal.stage,
            Deal.value,
            Deal.currency,
        ).filter(Deal.status == DealStatus.OPEN.value)
        if owner_id:
            query = query.filter(Deal.owner_id == owner_id)
        return query.all()

    def closed_deal_rows(
        self,
        start_utc: datetime,
        end_utc: datetime,
        owner_id: uuid.UUID | None = None,
    ):
        """(owner_id, status, value, currency, closed_at) for deals closed

        in ``[start_utc, end_utc)``. Callers derive org-local buckets from
        ``closed_at`` (the real close timestamp, not activity records).
        """
        query = self.db.query(
            Deal.owner_id,
            Deal.status,
            Deal.value,
            Deal.currency,
            Deal.closed_at,
        ).filter(
            Deal.status.in_([DealStatus.WON.value, DealStatus.LOST.value]),
            Deal.closed_at >= start_utc,
            Deal.closed_at < end_utc,
        )
        if owner_id:
            query = query.filter(Deal.owner_id == owner_id)
        return query.all()

    def lost_reason_counts(self, owner_id: uuid.UUID | None = None):
        """``(close_reason, count)`` pairs over all LOST deals in scope.

        Feeds the close-reason bars (#57): counts only — nothing monetary —
        so the breakdown is identical under every reporting currency.
        """
        query = (
            self.db.query(Deal.close_reason, func.count(Deal.id))
            .filter(Deal.status == DealStatus.LOST.value)
            .group_by(Deal.close_reason)
        )
        if owner_id:
            query = query.filter(Deal.owner_id == owner_id)
        return query.all()

    def deal_owners(self, owner_id: uuid.UUID | None = None):
        """Users owning at least one deal, ordered by name (the reps)."""
        query = (
            self.db.query(User.id, User.first_name, User.last_name)
            .filter(exists().where(Deal.owner_id == User.id))
            .order_by(User.first_name, User.last_name, User.id)
        )
        if owner_id:
            query = query.filter(User.id == owner_id)
        return query.all()

    # Companies

    def recent_companies(self, owner_id: uuid.UUID | None = None, limit: int = 4):
        """Most recently added companies, newest first."""
        query = self.db.query(Company)
        if owner_id:
            query = query.filter(Company.owner_id == owner_id)
        return (
            query.order_by(Company.created_at.desc(), Company.id.desc())
            .limit(limit)
            .all()
        )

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

    # Future pipeline (nurture prospects + parked deals, #40)

    def nurture_due_counts(
        self, today, upcoming_cutoff, owner_id: uuid.UUID | None = None
    ) -> tuple[int, int]:
        """(due, upcoming) nurture-prospect counts at org-local ``today``."""
        base = self.db.query(func.count(NurtureProspect.id))
        if owner_id:
            base = base.filter(NurtureProspect.owner_id == owner_id)
        due = base.filter(NurtureProspect.engage_on <= today).scalar() or 0
        upcoming = (
            base.filter(
                NurtureProspect.engage_on > today,
                NurtureProspect.engage_on <= upcoming_cutoff,
            ).scalar()
            or 0
        )
        return due, upcoming

    def parked_due_counts(
        self, today, upcoming_cutoff, owner_id: uuid.UUID | None = None
    ) -> tuple[int, int]:
        """(due, upcoming) parked-deal counts at org-local ``today``."""
        base = self.db.query(func.count(Deal.id)).filter(
            Deal.status == DealStatus.PARKED.value
        )
        if owner_id:
            base = base.filter(Deal.owner_id == owner_id)
        due = base.filter(Deal.parked_until <= today).scalar() or 0
        upcoming = (
            base.filter(
                Deal.parked_until > today,
                Deal.parked_until <= upcoming_cutoff,
            ).scalar()
            or 0
        )
        return due, upcoming

    def stalled_deals_count(self, today, owner_id: uuid.UUID | None = None) -> int:
        """Open deals nobody touched for a while (the pipeline's own rule)."""
        query = self.db.query(func.count(Deal.id)).filter(rules.is_stalled(today))
        if owner_id:
            query = query.filter(Deal.owner_id == owner_id)
        return query.scalar() or 0
