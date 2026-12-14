"""Owner / document-header models.

Two tables, one bounded context:

- ``OwnerProfile`` — an organisation (tenant): its identity, printed on every
  *live* document header, plus its slug and status. Every business row
  carries the ``owner_profile_id`` of the organisation it belongs to
  (``app.common.tenancy``).
- ``OwnerProfileSnapshot`` — an append-only, immutable copy of the profile
  as it was when a document was issued. Documents reference a snapshot, so
  editing the live profile never retroactively re-brands an issued document
  (locked product decision). Snapshots are content-addressed via
  ``content_hash`` so re-issuing while the profile is unchanged reuses the
  existing row instead of growing the table.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import Base
from app.common.tenancy import TenantScoped

# Id of the first organisation. Before organisations were plural there was
# one profile row with this fixed id; the tenancy migration assigned every
# existing record to it. New organisations get random ids.
FIRST_ORGANISATION_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

#: Lower-case letters, digits and inner hyphens, 2 to 40 characters.
SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{0,38}[a-z0-9]$"


class OwnerProfile(Base):
    """One organisation: identity printed on documents, slug and status."""

    __tablename__ = "owner_profiles"

    __table_args__ = (
        CheckConstraint(
            "char_length(full_name) > 0",
            name="ck_owner_profiles_full_name_not_blank",
        ),
        CheckConstraint("status IN ('active', 'suspended', 'removed')", name="status"),
        CheckConstraint(f"slug ~ '{SLUG_PATTERN}'", name="slug_format"),
        # Names are unique among organisations still in use, ignoring case;
        # a removed organisation frees its name.
        Index(
            "uq_owner_profiles_full_name_lower",
            text("lower(full_name)"),
            unique=True,
            postgresql_where=text("status <> 'removed'"),
            sqlite_where=text("status <> 'removed'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    slug: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        unique=True,
        comment="Short name that addresses the organisation in links (?org=)",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        server_default=text("'active'"),
        comment=(
            "active | suspended (platform operator only) | removed (by its "
            "own admin; restored by the platform operator)"
        ),
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # "Location/Watermark": a short display string rendered as a subtle
    # location/watermark line on the document header (product-clarified as
    # a display-only field; snapshotted like the rest).
    location_watermark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    vat_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    vat_rate: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    tax_pin: Mapped[str | None] = mapped_column(String(50), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Opaque, sanitized storage key (not a servable path) for the logo, or
    # NULL when no logo is set. Served/streamed via StorageService.
    logo_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # App icon (browser tab favicon), same storage rules as the logo.
    icon_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Bumped by every organisation settings change (profile, branding,
    # locale, logo, icon). Returned on every authenticated response as
    # X-Settings-Version so open tabs refetch settings when it moves.
    settings_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="Monotonic version of the organisation's settings",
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
        return f"<OwnerProfile {self.full_name!r}>"


class OwnerModuleSetting(Base):
    """Per-owner module entitlement (feature toggle) override.

    One row per (owner profile, module key) — but only when the default is
    overridden: a MISSING row means the module is ENABLED (default-on), so a
    fresh install exposes every module without any seeding. Essential
    modules (see ``ESSENTIAL_MODULES``) never get a disabled row; the admin
    API rejects such attempts with a 422.
    """

    __tablename__ = "owner_module_settings"

    __table_args__ = (
        UniqueConstraint(
            "owner_profile_id",
            "module_key",
            name="uq_owner_module_settings_profile_module",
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
        ForeignKey("owner_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    module_key: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="ModuleKey value this row overrides (missing row = enabled)",
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="Admin user who last changed this toggle (null = system)",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=lambda: datetime.now(UTC),
    )

    def __repr__(self) -> str:
        return f"<OwnerModuleSetting {self.module_key}={self.enabled}>"


class OwnerProfileSnapshot(TenantScoped, Base):
    """Immutable, append-only snapshot of the profile at issue time.

    Never updated after creation. ``content_hash`` is a digest of the
    snapshotted fields so an unchanged profile maps to a single reusable row.
    """

    __tablename__ = "owner_profile_snapshots"

    __table_args__ = (
        CheckConstraint(
            "char_length(content_hash) > 0",
            name="ck_owner_snapshots_hash_not_blank",
        ),
        # One snapshot per organisation and content.
        UniqueConstraint(
            "owner_profile_id",
            "content_hash",
            name="uq_owner_snapshots_content_hash",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    # Content digest of all snapshotted fields; unique within the
    # organisation so identical profile state collapses to one row
    # (re-issuing doesn't grow the table).
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    location_watermark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    vat_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    vat_rate: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    tax_pin: Mapped[str | None] = mapped_column(String(50), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    logo_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Snapshotted from Settings > Documents so the issued document's
    # jurisdiction-aware compliance label is frozen at issue time and a later
    # change cannot re-label an already-sent document.
    jurisdiction: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # The document's look at issue time, frozen with the header so a later
    # Colours or Locale change never alters an issued document. NULL (every
    # snapshot taken before settings existed) prints the original look.
    date_style: Mapped[str | None] = mapped_column(String(20), nullable=True)
    currency_display: Mapped[str | None] = mapped_column(String(10), nullable=True)
    header_colour: Mapped[str | None] = mapped_column(String(7), nullable=True)
    accent_colour: Mapped[str | None] = mapped_column(String(7), nullable=True)

    # Brand line and how to pay, frozen at issue time like the rest of the
    # header: changing the bank account in Settings must never change where
    # an invoice already sent asks to be paid. NULL prints neither.
    document_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    tagline: Mapped[str | None] = mapped_column(String(120), nullable=True)
    payment_details: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment="Settings > Payment details (M-Pesa and bank) at issue time",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return f"<OwnerProfileSnapshot {self.content_hash[:8]}>"
