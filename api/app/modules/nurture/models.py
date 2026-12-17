"""SQLAlchemy model of the future pipeline."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.tenancy import TenantScoped
from app.constants.enums import PlannedDealType

_TYPE_CHECK_VALUES = ", ".join(f"'{m.value}'" for m in PlannedDealType)


class PlannedDeal(TenantScoped, Base):
    """An opportunity to pick up on a later date.

    Nurtured ones are not ready yet; parked ones were and are on hold. Moving
    one to the pipeline sets ``moved_at`` and links the deal. A parked deal is
    linked from the moment it is parked, with ``moved_at`` still empty.
    """

    __tablename__ = "planned_deals"

    __table_args__ = (
        # A deal has one planned deal, however often it is parked.
        UniqueConstraint("owner_profile_id", "deal_id", name="uq_planned_deals_deal"),
        ForeignKeyConstraint(
            ["owner_profile_id", "company_id"],
            ["companies.owner_profile_id", "companies.id"],
            name="fk_planned_deals_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "deal_id"],
            ["deals.owner_profile_id", "deals.id"],
            name="fk_planned_deals_deal",
            ondelete="RESTRICT",
        ),
        CheckConstraint(currency_check(), name="valid_currency"),
        CheckConstraint(f"type IN ({_TYPE_CHECK_VALUES})", name="valid_type"),
        CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        CheckConstraint("est_value >= 0", name="est_value_not_negative"),
        CheckConstraint(
            "moved_at IS NULL OR deal_id IS NOT NULL", name="deal_once_moved"
        ),
        Index("ix_planned_deals_company", "company_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    title: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="What we would sell them"
    )

    type: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=PlannedDealType.NURTURE.value,
        server_default=text("'nurture'"),
    )

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Sales rep; null only on ones from before it was asked",
    )

    engage_on: Mapped[date] = mapped_column(
        Date, nullable=False, index=True, comment="When to pick it up"
    )

    est_value: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True, comment="Estimated annual value"
    )

    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, comment="The company's, or the parked deal's"
    )

    why: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Why we are waiting"
    )

    next_step: Mapped[str | None] = mapped_column(String(500), nullable=True)

    deal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="The deal it became, or the parked deal it holds",
    )

    moved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it moved to the pipeline",
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=lambda: datetime.now(UTC),
    )

    company = relationship(
        "Company",
        primaryjoin="Company.id == foreign(PlannedDeal.company_id)",
        lazy="joined",
    )

    owner = relationship("User", foreign_keys=[owner_id], lazy="joined")

    deal = relationship(
        "Deal", primaryjoin="Deal.id == foreign(PlannedDeal.deal_id)", lazy="select"
    )

    def __repr__(self) -> str:
        return (
            f"<PlannedDeal(id={self.id}, title='{self.title}', "
            f"engage_on={self.engage_on})>"
        )
