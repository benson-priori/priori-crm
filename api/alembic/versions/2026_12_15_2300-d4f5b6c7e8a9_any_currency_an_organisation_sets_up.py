"""Records can be in any currency an organisation sets up

Revision ID: d4f5b6c7e8a9
Revises: c3e4a5b6d7f8
Create Date: 2026-12-15 23:00:00.000000

Every "KES or USD" check becomes "a three-letter code". Which codes an
organisation may use is its Currencies setting, checked by the application.
No stored value changes.

The downgrade puts the old checks back. PostgreSQL refuses it while any record
is in another currency: correct those records first.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4f5b6c7e8a9"
down_revision: str | None = "c3e4a5b6d7f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, column, constraint name as the models declare it)
_CHECKS = (
    ("customers", "currency", "ck_customers_valid_currency"),
    ("customers", "primary_currency", "ck_customers_valid_primary_currency"),
    (
        "customer_billing_profiles",
        "currency",
        "ck_customer_billing_profiles_valid_currency",
    ),
    ("deals", "currency", "ck_deals_valid_currency"),
    ("expenses", "currency", "ck_expenses_valid_currency"),
    ("invoices", "currency", "ck_invoices_valid_currency"),
    ("purchase_orders", "currency", "ck_purchase_orders_valid_currency"),
    ("quotes", "currency", "ck_quotes_valid_currency"),
    ("vendors", "currency", "ck_vendors_valid_currency"),
)


def _checks_on(table: str, column: str) -> list[str]:
    """The checks on this one column.

    Looked up, because the naming convention prefixed the declared names and
    shortened the long ones.
    """
    return list(
        op.get_bind().scalars(
            sa.text(
                "SELECT c.conname FROM pg_constraint c "
                "JOIN pg_attribute a ON a.attrelid = c.conrelid "
                "AND c.conkey = ARRAY[a.attnum] "
                "WHERE c.contype = 'c' AND c.conrelid = to_regclass(:table) "
                "AND a.attname = :column"
            ),
            {"table": table, "column": column},
        )
    )


def _replace(rule: str) -> None:
    for table, column, name in _CHECKS:
        for actual in _checks_on(table, column):
            op.execute(f'ALTER TABLE {table} DROP CONSTRAINT "{actual}"')
        condition = rule.format(column=column)
        if column == "primary_currency":
            condition = f"primary_currency IS NULL OR ({condition})"
        op.create_check_constraint(name, table, condition)


def upgrade() -> None:
    _replace("length({column}) = 3 AND {column} = upper({column})")


def downgrade() -> None:
    _replace("{column} IN ('KES', 'USD')")
