"""SQLAlchemy model for Sales Desk companies.

A company is someone the team sells to. It becomes a customer of Business
Central when it is linked to one, by hand or when its first accepted quote is
synced; until then nothing about it appears among the customers.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.tenancy import TenantScoped


class Company(TenantScoped, Base):
    """One company on the Sales Desk.

    Its status (prospect, onboarding, customer) is derived from its deals,
    onboardings and link, never stored.
    """

    __tablename__ = "companies"

    __table_args__ = (
        # Lets deals, onboardings and quotes reference (organisation, company).
        UniqueConstraint("owner_profile_id", "id", name="uq_companies_owner_id"),
        Index(
            "uq_companies_owner_name",
            "owner_profile_id",
            text("lower(name)"),
            unique=True,
        ),
        # A customer belongs to one company at most; unlinked ones do not count.
        UniqueConstraint(
            "owner_profile_id", "customer_id", name="uq_companies_customer"
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "customer_id"],
            ["customers.owner_profile_id", "customers.id"],
            name="fk_companies_customer",
            ondelete="RESTRICT",
        ),
        CheckConstraint(currency_check(), name="valid_currency"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)

    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)

    contact: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Main contact person"
    )

    email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)

    city: Mapped[str | None] = mapped_column(String(100), nullable=True)

    tenant_domain: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Microsoft 365 tenant domain"
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        comment="Currency its deals start in; locked once it has a deal",
    )

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Sales rep who looks after the company",
    )

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="Business Central customer, once it is one",
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, comment="User who added the company"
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

    owner = relationship("User", foreign_keys=[owner_id], lazy="joined")

    customer = relationship(
        "Customer",
        primaryjoin="Customer.id == foreign(Company.customer_id)",
        lazy="joined",
    )

    def __repr__(self) -> str:
        return f"<Company(id={self.id}, name={self.name!r})>"
