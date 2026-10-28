"""Currencies: US dollars and Kenyan shillings only.

Revision ID: 5a1b2c3d4e5f
Revises: 4f8c2d1a9b6e
Create Date: 2026-09-28 09:00:00.000000

EUR and GBP are removed from the product. Every currency check becomes
``IN ('KES', 'USD')``, and ``customers.currency`` gains the check its model
declares but no earlier migration created.

Refuses to run while any record still uses another currency: rows in a
removed currency cannot be converted safely, so they must be corrected (or
the release held) first. The error names each table and its count.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5a1b2c3d4e5f"
down_revision: str | None = "4f8c2d1a9b6e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, constraint name as the models declare it)
_CHECKS = (
    ("customers", "ck_customers_valid_currency"),
    ("vendors", "ck_vendors_valid_currency"),
    ("invoices", "ck_invoices_valid_currency"),
    ("quotes", "ck_quotes_valid_currency"),
    ("expenses", "ck_expenses_valid_currency"),
    ("purchase_orders", "ck_purchase_orders_valid_currency"),
    ("purchase_order_payments", "ck_po_payments_valid_currency"),
)


def _actual_name(table: str, name: str) -> str:
    # The metadata naming convention prefixes check names with
    # "ck_<table>_"; the existing constraints carry that doubled form.
    return f"ck_{table}_{name}"


def _require_supported_currencies() -> None:
    bind = op.get_bind()
    offenders = []
    for table, _name in _CHECKS:
        count = bind.execute(
            sa.text(
                f"SELECT count(*) FROM {table} "  # noqa: S608 - fixed table names
                "WHERE currency IS NOT NULL AND currency NOT IN ('KES', 'USD')"
            )
        ).scalar()
        if count:
            offenders.append(f"{table}: {count}")
    if offenders:
        raise RuntimeError(
            "Records still use a currency other than KES or USD ("
            + ", ".join(offenders)
            + "). Correct them before upgrading."
        )


def upgrade() -> None:
    _require_supported_currencies()
    for table, name in _CHECKS:
        op.execute(
            f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS "{_actual_name(table, name)}"'
        )
        op.create_check_constraint(name, table, "currency IN ('KES', 'USD')")


def downgrade() -> None:
    for table, name in _CHECKS:
        op.execute(
            f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS "{_actual_name(table, name)}"'
        )
        if table == "customers":
            # No earlier migration created this one.
            continue
        op.create_check_constraint(
            name, table, "currency IN ('KES', 'USD', 'EUR', 'GBP')"
        )
