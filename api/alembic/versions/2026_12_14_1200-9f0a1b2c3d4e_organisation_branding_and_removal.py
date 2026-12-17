"""Organisations: removed status, unique names, brand and payment details on snapshots

Revision ID: 9f0a1b2c3d4e
Revises: 8e9f0a1b2c3d
Create Date: 2026-12-14 12:00:00.000000

Business Central handoff §3, §6 and §7:

- ``owner_profiles.status`` gains ``removed``: an organisation its own admin
  took away. It keeps every record and only the platform operator restores it.
- Organisation names are unique among organisations not removed, ignoring
  case (``uq_owner_profiles_full_name_lower``). The upgrade stops with a
  list of the clashing names if any exist, rather than renaming anyone's
  organisation for them.
- ``owner_profile_snapshots`` gains ``document_name``, ``tagline`` and
  ``payment_details`` so an issued invoice keeps the brand line and the
  M-Pesa and bank details it was issued with. Existing snapshots stay NULL,
  which prints exactly what they printed before.

Payment details themselves are an organisation settings section (stored
overrides in ``organisation_settings``), which needs no schema change.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9f0a1b2c3d4e"
down_revision: str | None = "8e9f0a1b2c3d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _refuse_duplicate_names() -> None:
    clashes = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT lower(full_name) AS name, count(*) AS n FROM owner_profiles "
                "WHERE status <> 'removed' GROUP BY lower(full_name) HAVING count(*) > 1"
            )
        )
        .all()
    )
    if clashes:
        names = ", ".join(f"{row.name!r} ({row.n})" for row in clashes)
        raise RuntimeError(
            "Organisation names must be unique (ignoring case) before this "
            f"migration can run. Rename these first: {names}"
        )


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_owner_profiles_status"), "owner_profiles", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_owner_profiles_status"),
        "owner_profiles",
        "status IN ('active', 'suspended', 'removed')",
    )
    op.alter_column(
        "owner_profiles",
        "status",
        comment=(
            "active | suspended (platform operator only) | removed (by its "
            "own admin; restored by the platform operator)"
        ),
        existing_type=sa.String(20),
        existing_nullable=False,
    )

    _refuse_duplicate_names()
    op.create_index(
        "uq_owner_profiles_full_name_lower",
        "owner_profiles",
        [sa.text("lower(full_name)")],
        unique=True,
        postgresql_where=sa.text("status <> 'removed'"),
    )

    op.add_column(
        "owner_profile_snapshots",
        sa.Column("document_name", sa.String(60), nullable=True),
    )
    op.add_column(
        "owner_profile_snapshots",
        sa.Column("tagline", sa.String(120), nullable=True),
    )
    op.add_column(
        "owner_profile_snapshots",
        sa.Column(
            "payment_details",
            sa.JSON(),
            nullable=True,
            comment="Settings > Payment details (M-Pesa and bank) at issue time",
        ),
    )


def downgrade() -> None:
    op.drop_column("owner_profile_snapshots", "payment_details")
    op.drop_column("owner_profile_snapshots", "tagline")
    op.drop_column("owner_profile_snapshots", "document_name")
    op.drop_index("uq_owner_profiles_full_name_lower", table_name="owner_profiles")

    # A removed organisation has no place in the old lifecycle; suspending
    # it keeps it hidden and keeps its records.
    op.execute(
        "UPDATE owner_profiles SET status = 'suspended' WHERE status = 'removed'"
    )
    op.drop_constraint(
        op.f("ck_owner_profiles_status"), "owner_profiles", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_owner_profiles_status"),
        "owner_profiles",
        "status IN ('active', 'suspended')",
    )
    op.alter_column(
        "owner_profiles",
        "status",
        comment="active | suspended (platform operator only)",
        existing_type=sa.String(20),
        existing_nullable=False,
    )
