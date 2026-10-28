"""Organisation memberships: who belongs to which organisation, with what role.

A person's role is held per organisation, so the same person can be an
admin in one organisation and a member in another (ADR-0015).

Every role check reads the membership of the organisation the request acts
in (the token's ``org`` claim): authentication copies it onto the loaded
user for the request. ``users.role`` only tells the platform operator
(super admin) apart from organisation users.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import Base

MEMBER_ROLES = ("admin", "manager", "member")
MEMBER_STATUSES = ("invited", "active", "deactivated")


class OrganisationMembership(Base):
    """One person's membership of one organisation."""

    __tablename__ = "organisation_memberships"

    __table_args__ = (
        CheckConstraint(
            "role IN ('admin', 'manager', 'member')",
            name="role",
        ),
        CheckConstraint(
            "status IN ('invited', 'active', 'deactivated')",
            name="status",
        ),
        # A person's organisations (the switcher, sign-in).
        Index("ix_organisation_memberships_user", "user_id"),
    )

    owner_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owner_profiles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        server_default=text("'active'"),
        comment="invited (has not signed in yet) | active | deactivated",
    )
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    invited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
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

    def __repr__(self) -> str:
        return f"<OrganisationMembership {self.user_id} {self.role}/{self.status}>"
