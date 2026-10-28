"""Add terms_and_conditions to invoices and quotes

Revision ID: 1ded0125b208
Revises: a7c4e91f2b38
Create Date: 2026-09-20 07:00:00.000000

Invoices and quotes had only a single ``notes`` column. Purchase orders
already carry ``notes`` and ``terms_and_conditions`` as two separate fields
so the UI can show "Terms of Service" and "Notes" distinctly; this brings
invoices and quotes into line with that pattern.

Nullable, mirroring purchase_orders.terms_and_conditions: existing rows keep
a NULL value and their documents simply omit the Terms of Service section.

Clean upgrade/downgrade on PostgreSQL 16.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1ded0125b208"
down_revision: Union[str, None] = "a7c4e91f2b38"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ("invoices", "quotes")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(
            table, sa.Column("terms_and_conditions", sa.Text(), nullable=True)
        )


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_column(table, "terms_and_conditions")
