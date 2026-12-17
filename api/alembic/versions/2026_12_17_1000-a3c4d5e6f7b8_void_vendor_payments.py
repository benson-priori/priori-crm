"""Void a vendor payment that was recorded by mistake

Revision ID: a3c4d5e6f7b8
Revises: f2b3c4d5e6a7
Create Date: 2026-12-17 10:00:00.000000

Adds when a vendor payment was voided, by whom and why, as customer payments
have. Every column is empty on existing rows, and no row changes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a3c4d5e6f7b8"
down_revision: str | None = "f2b3c4d5e6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "expense_payments"


def upgrade() -> None:
    for column in (
        sa.Column(
            "voided_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When it was voided. A voided payment counts nowhere",
        ),
        sa.Column(
            "voided_by",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="User who voided this payment",
        ),
        sa.Column(
            "void_reason",
            sa.String(500),
            nullable=True,
            comment="Why it was voided",
        ),
    ):
        op.add_column(TABLE, column)
    op.create_check_constraint(
        "ck_expense_payments_void_has_reason",
        TABLE,
        "(voided_at IS NULL) = (void_reason IS NULL)",
    )


def downgrade() -> None:
    """Refuses while a payment is voided: the older version would count it."""
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    voided = op.get_bind().scalar(
        sa.text(f"SELECT count(*) FROM {TABLE} WHERE voided_at IS NOT NULL")
    )
    if voided:
        raise RuntimeError(
            f"{voided} voided vendor payment(s) would count again. Remove them first."
        )
    op.drop_constraint("ck_expense_payments_void_has_reason", TABLE, type_="check")
    for column in ("void_reason", "voided_by", "voided_at"):
        op.drop_column(TABLE, column)
