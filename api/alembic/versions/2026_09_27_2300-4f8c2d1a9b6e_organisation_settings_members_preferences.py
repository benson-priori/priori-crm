"""Organisation settings, memberships and personal preferences

Revision ID: 4f8c2d1a9b6e
Revises: 1ded0125b208
Create Date: 2026-09-27 23:00:00.000000

Phase 1 and 2 of docs/plans/organisation-settings-preferences-switcher.md,
plus per-organisation memberships:

- owner_profiles: ``settings_version`` (bumped by every settings change and
  sent to clients as X-Settings-Version) and ``icon_storage_key`` (app icon).
- owner_profile_snapshots: the document look frozen at issue time
  (``date_style``, ``currency_display``, ``header_colour``,
  ``accent_colour``). NULL on every existing snapshot = the original look.
- organisation_settings: stored overrides per (organisation, section).
- organisation_settings_history: append-only change history.
- user_preferences: one person's preferences.
- organisation_memberships: who belongs to which organisation with what
  role, backfilled with one row per existing tenant user for the single
  organisation (when its profile row exists; the members screen fills any
  gap on first use).

All additive: existing rows keep working unchanged. Clean upgrade/downgrade
on PostgreSQL 16.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = "4f8c2d1a9b6e"
down_revision: Union[str, None] = "1ded0125b208"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SINGLETON_PROFILE_ID = "00000000-0000-0000-0000-000000000001"


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
    )


def upgrade() -> None:
    op.add_column(
        "owner_profiles",
        sa.Column(
            "settings_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
            comment="Monotonic version of the organisation's settings",
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column("icon_storage_key", sa.String(512), nullable=True),
    )

    for name, length in (
        ("date_style", 20),
        ("currency_display", 10),
        ("header_colour", 7),
        ("accent_colour", 7),
    ):
        op.add_column(
            "owner_profile_snapshots",
            sa.Column(name, sa.String(length), nullable=True),
        )

    op.create_table(
        "organisation_settings",
        sa.Column(
            "owner_profile_id",
            UUID(as_uuid=True),
            sa.ForeignKey(
                "owner_profiles.id",
                ondelete="CASCADE",
                name="fk_organisation_settings_owner_profile_id_owner_profiles",
            ),
            nullable=False,
        ),
        sa.Column("section", sa.String(40), nullable=False),
        sa.Column(
            "value",
            sa.JSON(),
            nullable=False,
            comment="Only the fields that differ from the section's defaults",
        ),
        sa.Column("updated_by", UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint(
            "owner_profile_id", "section", name="pk_organisation_settings"
        ),
    )

    op.create_table(
        "organisation_settings_history",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "owner_profile_id",
            UUID(as_uuid=True),
            sa.ForeignKey(
                "owner_profiles.id",
                ondelete="CASCADE",
                name="fk_org_settings_history_owner_profile",
            ),
            nullable=False,
        ),
        sa.Column("section", sa.String(40), nullable=False),
        sa.Column(
            "settings_version",
            sa.Integer(),
            nullable=False,
            comment="owner_profiles.settings_version after this change",
        ),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("actor_id", UUID(as_uuid=True), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name="pk_organisation_settings_history"),
    )
    op.create_index(
        "ix_organisation_settings_history_owner_created",
        "organisation_settings_history",
        ["owner_profile_id", "created_at"],
    )

    op.create_table(
        "user_preferences",
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="CASCADE",
                name="fk_user_preferences_user_id_users",
            ),
            nullable=False,
        ),
        sa.Column(
            "value",
            sa.JSON(),
            nullable=False,
            comment="Only the preferences that differ from the defaults",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint("user_id", name="pk_user_preferences"),
    )

    op.create_table(
        "organisation_memberships",
        sa.Column(
            "owner_profile_id",
            UUID(as_uuid=True),
            sa.ForeignKey(
                "owner_profiles.id",
                ondelete="CASCADE",
                name="fk_organisation_memberships_owner_profile_id_owner_profiles",
            ),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="CASCADE",
                name="fk_organisation_memberships_user_id_users",
            ),
            nullable=False,
        ),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'active'"),
            comment="invited (has not signed in yet) | active | deactivated",
        ),
        sa.Column("invited_by", UUID(as_uuid=True), nullable=True),
        sa.Column("invited_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint(
            "owner_profile_id", "user_id", name="pk_organisation_memberships"
        ),
        sa.CheckConstraint(
            "role IN ('admin', 'manager', 'member')",
            # Expanded by the naming convention to ck_organisation_memberships_role.
            name="role",
        ),
        sa.CheckConstraint(
            "status IN ('invited', 'active', 'deactivated')",
            name="status",
        ),
    )
    op.create_index(
        "ix_organisation_memberships_user",
        "organisation_memberships",
        ["user_id"],
    )

    # Every existing tenant user belongs to the single organisation, with the
    # role they already have.
    op.execute(
        sa.text(
            """
            INSERT INTO organisation_memberships (owner_profile_id, user_id, role, status)
            SELECT CAST(:owner AS uuid), u.id, u.role,
                   CASE WHEN u.is_active THEN 'active' ELSE 'deactivated' END
            FROM users AS u
            WHERE u.role IN ('admin', 'manager', 'member')
              AND EXISTS (SELECT 1 FROM owner_profiles WHERE id = CAST(:owner AS uuid))
            ON CONFLICT DO NOTHING
            """
        ).bindparams(owner=_SINGLETON_PROFILE_ID)
    )


def downgrade() -> None:
    op.drop_index(
        "ix_organisation_memberships_user", table_name="organisation_memberships"
    )
    op.drop_table("organisation_memberships")
    op.drop_table("user_preferences")
    op.drop_index(
        "ix_organisation_settings_history_owner_created",
        table_name="organisation_settings_history",
    )
    op.drop_table("organisation_settings_history")
    op.drop_table("organisation_settings")
    for name in ("accent_colour", "header_colour", "currency_display", "date_style"):
        op.drop_column("owner_profile_snapshots", name)
    op.drop_column("owner_profiles", "icon_storage_key")
    op.drop_column("owner_profiles", "settings_version")
