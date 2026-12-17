"""Invoices and expenses can carry an exchange rate for the VAT report

Revision ID: c3e4a5b6d7f8
Revises: b2d3f4a5c6e7
Create Date: 2026-12-15 21:00:00.000000

Adds ``exchange_rate`` (shillings per unit of the document's currency) to
``invoices`` and ``expenses``. It starts empty everywhere, so no stored value
changes. The downgrade drops the column with any rates entered since.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3e4a5b6d7f8"
down_revision: str | None = "b2d3f4a5c6e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("invoices", "expenses")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(
            table,
            sa.Column(
                "exchange_rate",
                sa.Numeric(14, 6),
                nullable=True,
                comment="Shillings per unit of the document currency, for the VAT report",
            ),
        )
        op.create_check_constraint(
            op.f(f"ck_{table}_exchange_rate"),
            table,
            "exchange_rate IS NULL OR (exchange_rate > 0 AND currency <> 'KES')",
        )


def downgrade() -> None:
    for table in _TABLES:
        op.drop_constraint(op.f(f"ck_{table}_exchange_rate"), table, type_="check")
        op.drop_column(table, "exchange_rate")
