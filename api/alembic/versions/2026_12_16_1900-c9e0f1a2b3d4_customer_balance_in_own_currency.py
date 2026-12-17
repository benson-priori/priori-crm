"""Customer balances in the customer's own currency only

Revision ID: c9e0f1a2b3d4
Revises: b8d9e0f1a2c3
Create Date: 2026-12-16 19:00:00.000000

``customers.balance`` added up unpaid invoices whatever currency they were in.
It now covers the customer's own currency; what they owe in others is read from
their invoices. Only customers with an issued invoice in another currency
change, and going down adds everything up again, as the older code does.
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e0f1a2b3d4"
down_revision: str | None = "b8d9e0f1a2c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    _recompute("AND i.currency = c.currency")


def downgrade() -> None:
    _recompute("")


def _recompute(which: str) -> None:
    """Set the balance to the unpaid part of the issued invoices ``which`` keeps."""
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    changed = op.get_bind().execute(
        sa.text(
            f"""
            UPDATE customers c
            SET balance = greatest(0, coalesce((
                SELECT sum(i.balance_due) FROM invoices i
                WHERE i.customer_id = c.id AND i.status = 'sent' {which}
            ), 0))
            WHERE EXISTS (
                SELECT 1 FROM invoices i
                WHERE i.customer_id = c.id AND i.status = 'sent'
                AND i.currency <> c.currency
            )
            """
        )
    )
    log.info("Recomputed %d customer balances", changed.rowcount)
