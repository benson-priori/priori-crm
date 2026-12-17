"""SQLAlchemy models of Sales Desk onboardings.

An onboarding is the checklist that gets a new customer live. Winning a deal
starts one, unless the company has one under way. Its tasks are copied from the
settings checklist, whose version it keeps.
"""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.database import Base
from app.common.tenancy import TenantScoped


class Onboarding(TenantScoped, Base):
    """One delivery to a company. Its status is worked out from its tasks.

    Active until it is marked complete; the service keeps a company to one
    active onboarding.
    """

    __tablename__ = "onboardings"

    __table_args__ = (
        CheckConstraint(
            "template_version > 0",
            name="ck_onboardings_template_version_positive",
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "company_id"],
            ["companies.owner_profile_id", "companies.id"],
            name="fk_onboardings_company",
            ondelete="RESTRICT",
        ),
        CheckConstraint("target_on >= start_on", name="target_after_start"),
        Index("ix_onboardings_company_created", "company_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    deal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("deals.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="The won deal it delivers, if any",
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, comment="Company being onboarded"
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Who delivers it",
    )

    start_on: Mapped[date] = mapped_column(Date, nullable=False)

    target_on: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Go-live date; null only on ones from before it was asked",
    )

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )

    template_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment=(
            "Owner onboarding-template version this checklist was created "
            "from (template versioning: later edits never mutate it)"
        ),
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it was marked complete",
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
    deal = relationship("Deal", lazy="joined")

    owner = relationship("User", foreign_keys=[owner_id], lazy="joined")

    company = relationship(
        "Company",
        primaryjoin="Company.id == foreign(Onboarding.company_id)",
        lazy="joined",
    )

    tasks = relationship(
        "OnboardingTask",
        back_populates="onboarding",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="OnboardingTask.position",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return (
            f"<Onboarding(id={self.id}, company_id={self.company_id}, "
            f"deal_id={self.deal_id})>"
        )


class OnboardingTask(TenantScoped, Base):
    """One task of an onboarding."""

    __tablename__ = "onboarding_tasks"

    __table_args__ = (
        UniqueConstraint(
            "onboarding_id", "position", name="uq_onboarding_tasks_position"
        ),
        CheckConstraint("position > 0", name="ck_onboarding_tasks_position_positive"),
        CheckConstraint(
            "length(trim(label)) > 0",
            name="ck_onboarding_tasks_label_not_empty",
        ),
        CheckConstraint("NOT (done AND waiting)", name="waiting_only_when_open"),
        # done and completed_at always move together.
        CheckConstraint(
            "(done = true AND completed_at IS NOT NULL) OR "
            "(done = false AND completed_at IS NULL)",
            name="ck_onboarding_tasks_done_completed_at_consistent",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    onboarding_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("onboardings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="1-based step order ('Step N' in the design)",
    )

    label: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Task label copied from the template at creation",
    )

    done: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Whether this step is complete",
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the step was completed (null while not done)",
    )

    waiting: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Waiting on the customer",
    )

    note: Mapped[str | None] = mapped_column(Text, nullable=True)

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

    onboarding = relationship("Onboarding", back_populates="tasks")

    def __repr__(self) -> str:
        return (
            f"<OnboardingTask(onboarding_id={self.onboarding_id}, "
            f"position={self.position}, label='{self.label}', done={self.done})>"
        )
