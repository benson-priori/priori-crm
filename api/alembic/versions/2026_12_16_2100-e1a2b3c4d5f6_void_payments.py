"""Void a customer payment that was recorded by mistake

Revision ID: e1a2b3c4d5f6
Revises: d0f1a2b3c4e5
Create Date: 2026-12-16 21:00:00.000000

Adds when a payment was voided, by whom and why. Every column is empty on
existing rows, and no row changes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e1a2b3c4d5f6"
down_revision: str | None = "d0f1a2b3c4e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "payments",
        sa.Column(
            "voided_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When it was voided. A voided payment counts nowhere",
        ),
    )
    op.add_column(
        "payments",
        sa.Column(
            "voided_by",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="User who voided this payment",
        ),
    )
    op.add_column(
        "payments",
        sa.Column(
            "void_reason",
            sa.String(500),
            nullable=True,
            comment="Why it was voided",
        ),
    )
    op.create_check_constraint(
        "ck_payments_void_has_reason",
        "payments",
        "(voided_at IS NULL) = (void_reason IS NULL)",
    )


def downgrade() -> None:
    """Refuses while a payment is voided: the older version would count it."""
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    voided = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM payments WHERE voided_at IS NOT NULL")
    )
    if voided:
        raise RuntimeError(
            f"{voided} voided payment(s) would count again. Remove them first."
        )
    op.drop_constraint("ck_payments_void_has_reason", "payments", type_="check")
    for column in ("void_reason", "voided_by", "voided_at"):
        op.drop_column("payments", column)
