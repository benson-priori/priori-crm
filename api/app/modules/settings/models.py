"""Organisation settings storage.

- ``OrganisationSetting``: one row per (owner profile, section) holding only
  the values the organisation changed; defaults live in ``sections.py``.
- ``OrganisationSettingsHistory``: an append-only record of every change,
  shown under Settings > History. Rows are never updated or deleted by
  application code.

Keyed by ``owner_profile_id`` from the start so the tables need no change
when organisations become plural.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import Base


class OrganisationSetting(Base):
    """The stored overrides of one settings section for one organisation."""

    __tablename__ = "organisation_settings"

    owner_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owner_profiles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    section: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        comment="Only the fields that differ from the section's defaults",
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=lambda: datetime.now(UTC),
    )

    def __repr__(self) -> str:
        return f"<OrganisationSetting {self.section}>"


class UserPreference(Base):
    """One person's preferences (only the values they changed).

    Keyed by the person alone: preferences follow them into every
    organisation they belong to.
    """

    __tablename__ = "user_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    value: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        comment="Only the preferences that differ from the defaults",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=lambda: datetime.now(UTC),
    )

    def __repr__(self) -> str:
        return f"<UserPreference {self.user_id}>"


class OrganisationSettingsHistory(Base):
    """One recorded settings change (append-only)."""

    __tablename__ = "organisation_settings_history"

    __table_args__ = (
        # Settings > History lists an organisation's changes newest first.
        Index(
            "ix_organisation_settings_history_owner_created",
            "owner_profile_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    owner_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        # Named explicitly: the naming convention would exceed 63 characters.
        ForeignKey(
            "owner_profiles.id",
            ondelete="CASCADE",
            name="fk_org_settings_history_owner_profile",
        ),
        nullable=False,
    )
    section: Mapped[str] = mapped_column(String(40), nullable=False)
    settings_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="owner_profiles.settings_version after this change",
    )
    before: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return f"<OrganisationSettingsHistory {self.section} v{self.settings_version}>"
