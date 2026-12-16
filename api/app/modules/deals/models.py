"""SQLAlchemy models for Sales Desk deals and their history.

A deal belongs to a company (``modules/companies``). Everything that happens
to it adds a :class:`DealActivity` line, and the date of the latest one is how
recently the deal was worked on.
"""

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
from app.constants.enums import (
    DealActivityType,
    DealLostReason,
    DealStage,
    DealStatus,
    DealWonReason,
    FollowUpType,
)

#: SQL IN-list literals shared by the ORM CHECK constraints and the Alembic
#: migration, derived from the enums so the two layers cannot drift.
_DEAL_STAGE_CHECK_VALUES = ", ".join(f"'{m.value}'" for m in DealStage)
_DEAL_STATUS_CHECK_VALUES = ", ".join(f"'{m.value}'" for m in DealStatus)
_DEAL_CLOSE_REASON_CHECK_VALUES = ", ".join(
    f"'{m.value}'" for m in (*DealWonReason, *DealLostReason)
)
_ACTIVITY_TYPE_CHECK_VALUES = ", ".join(f"'{m.value}'" for m in DealActivityType)
_FOLLOW_UP_TYPE_CHECK_VALUES = ", ".join(f"'{m.value}'" for m in FollowUpType)


class Deal(TenantScoped, Base):
    """One opportunity with a company.

    Open deals move freely between the stages. Winning or losing closes a
    deal; reopening puts it back in negotiation. A parked deal waits in the
    future pipeline (``parked_until``) and returns to ``resume_stage``.
    """

    __tablename__ = "deals"

    __table_args__ = (
        CheckConstraint(
            currency_check(),
            name="ck_deals_valid_currency",
        ),
        CheckConstraint(
            f"stage IN ({_DEAL_STAGE_CHECK_VALUES})",
            name="ck_deals_valid_stage",
        ),
        CheckConstraint(
            f"status IN ({_DEAL_STATUS_CHECK_VALUES})",
            name="ck_deals_valid_status",
        ),
        CheckConstraint(
            f"resume_stage IS NULL OR resume_stage IN ({_DEAL_STAGE_CHECK_VALUES})",
            name="ck_deals_valid_resume_stage",
        ),
        CheckConstraint(
            "close_reason IS NULL OR "
            f"close_reason IN ({_DEAL_CLOSE_REASON_CHECK_VALUES})",
            name="ck_deals_valid_close_reason",
        ),
        UniqueConstraint("owner_profile_id", "id", name="uq_deals_owner_id"),
        UniqueConstraint(
            "owner_profile_id", "deal_number", name="uq_deals_deal_number"
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "company_id"],
            ["companies.owner_profile_id", "companies.id"],
            name="fk_deals_company",
            ondelete="RESTRICT",
        ),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("probability BETWEEN 0 AND 100", name="valid_probability"),
        CheckConstraint(
            "(follow_up_on IS NULL AND follow_up_type IS NULL "
            "AND follow_up_note IS NULL) OR "
            "(follow_up_on IS NOT NULL AND follow_up_type IS NOT NULL "
            f"AND follow_up_type IN ({_FOLLOW_UP_TYPE_CHECK_VALUES}))",
            name="valid_follow_up",
        ),
        CheckConstraint("value >= 0", name="ck_deals_value_non_negative"),
        # Parked deals must always know when and where to resume …
        CheckConstraint(
            "status != 'parked' OR "
            "(parked_until IS NOT NULL AND resume_stage IS NOT NULL)",
            name="ck_deals_parked_fields_present",
        ),
        # … and park bookkeeping never lingers on non-parked deals.
        CheckConstraint(
            "status = 'parked' OR (parked_until IS NULL AND resume_stage IS NULL)",
            name="ck_deals_parked_fields_absent",
        ),
        # A closed deal knows when it closed, and a lost one why.
        CheckConstraint(
            "(status IN ('won', 'lost')) = (closed_at IS NOT NULL)",
            name="closed_at_when_closed",
        ),
        CheckConstraint(
            "status <> 'lost' OR close_reason IS NOT NULL", name="lost_reason_present"
        ),
        CheckConstraint(
            "status IN ('won', 'lost') OR "
            "(close_reason IS NULL AND close_note IS NULL)",
            name="close_details_only_when_closed",
        ),
        # List filters, and the per-company totals on the Companies screen.
        Index("ix_deals_status_stage", "status", "stage"),
        Index("ix_deals_owner_status", "owner_id", "status"),
        Index("ix_deals_company_status", "company_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    deal_number: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="Number within the organisation (DL-0001)"
    )

    name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="What is being sold, in a few words"
    )

    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Sales rep who owns this deal",
    )

    value: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        comment="Annual deal value (ARR) in the deal currency",
    )

    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, comment="Locked once the deal has a quote"
    )

    expected_close: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="When it should close; null only on deals from before this was asked",
    )

    probability: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Chance of winning in percent, when set by hand; null = the stage's",
    )

    follow_up_on: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="Date of the next contact, if one is planned"
    )

    follow_up_type: Mapped[str | None] = mapped_column(
        String(10), nullable=True, comment="call | email | meeting"
    )

    follow_up_note: Mapped[str | None] = mapped_column(String(500), nullable=True)

    stage: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DealStage.ACTIVATION,
        server_default=text("'activation'"),
        index=True,
        comment="Current (or last open) pipeline stage",
    )

    status: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=DealStatus.OPEN,
        server_default=text("'open'"),
        index=True,
        comment="Deal lifecycle status: open | won | lost | parked",
    )

    parked_until: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Re-engage date while the deal sits in the future pipeline",
    )

    resume_stage: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="Stage the deal returns to when re-engaged from parking",
    )

    close_reason: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Why the deal was lost (older won deals have a reason too)",
    )

    close_note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Note written at close, if any",
    )

    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the deal was closed (won or lost)",
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who created this deal",
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="Optimistic-locking version counter",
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

    # Relationships
    company = relationship(
        "Company", primaryjoin="Company.id == foreign(Deal.company_id)", lazy="joined"
    )

    owner = relationship("User", foreign_keys=[owner_id], lazy="joined")

    activities = relationship(
        "DealActivity",
        back_populates="deal",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DealActivity.activity_date, DealActivity.created_at",
        lazy="selectin",
    )

    @property
    def is_open(self) -> bool:
        return self.status == DealStatus.OPEN

    @property
    def is_closed(self) -> bool:
        return self.status in (DealStatus.WON, DealStatus.LOST)

    def __repr__(self) -> str:
        return (
            f"<Deal(id={self.id}, number={self.deal_number}, "
            f"stage={self.stage}, status={self.status}, value={self.value})>"
        )


class DealActivity(TenantScoped, Base):
    """One line of a deal's history. Never edited.

    ``stage_label`` is the stage (or the closing or parking) the deal was at
    when the line was written, so history does not change as the deal moves.
    """

    __tablename__ = "deal_activities"

    __table_args__ = (
        CheckConstraint(
            "length(trim(note)) > 0",
            name="ck_deal_activities_note_not_empty",
        ),
        CheckConstraint(f"type IN ({_ACTIVITY_TYPE_CHECK_VALUES})", name="valid_type"),
        # History reads: newest/oldest record per deal.
        Index(
            "ix_deal_activities_deal_date",
            "deal_id",
            "activity_date",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    deal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    type: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment="call | email | meeting | note | stage | quote | won | lost",
    )

    stage_label: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Display label of the record (stage name or lifecycle event)",
    )

    note: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="What happened",
    )

    activity_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Day it happened, in the organisation's time zone",
    )

    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="User who wrote the record (null = system)",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    deal = relationship("Deal", back_populates="activities")

    author = relationship("User", foreign_keys=[author_id], lazy="joined")

    def __repr__(self) -> str:
        return (
            f"<DealActivity(deal_id={self.deal_id}, "
            f"stage_label='{self.stage_label}', date={self.activity_date})>"
        )
