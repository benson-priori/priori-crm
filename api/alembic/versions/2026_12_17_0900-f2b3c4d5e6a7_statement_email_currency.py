"""Remember which currency an emailed statement was narrowed to

Revision ID: f2b3c4d5e6a7
Revises: e1a2b3c4d5f6
Create Date: 2026-12-17 09:00:00.000000

The PDF is made when the email goes out, so a retry must know it. The column
is empty on existing rows, which keep every currency.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2b3c4d5e6a7"
down_revision: str | None = "e1a2b3c4d5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "email_outbox",
        sa.Column(
            "statement_currency",
            sa.String(length=3),
            nullable=True,
            comment="The one currency of an attached statement; null has them all",
        ),
    )


def downgrade() -> None:
    op.drop_column("email_outbox", "statement_currency")
