"""Core sales: derived statuses, payment and customer numbers, 7-day terms

Revision ID: a1c2e3f4b5d6
Revises: 9f0a1b2c3d4e
Create Date: 2026-12-15 12:00:00.000000

Business Central handoff §3 and §4. No document total is changed.

Schema
- ``invoices.status`` stores draft, sent or canceled only; paid, partial and
  overdue are derived from the balance and due date on every read.
  ``quotes.status`` no longer stores expired.
- ``invoices.canceled_at`` and ``invoices.overdue_notified_at`` are new.
- ``payments.payment_number`` (PMT-0001) and ``customers.customer_code``
  (CUS-0001) are new and unique within an organisation.
- Customer billing profiles accept "7 days" payment terms.

Data
- Partial, paid and overdue invoices become sent. Expired quotes become sent
  if they had been sent, else draft; they still show as expired.
- ``canceled_at`` comes from the audit trail, and stays NULL for invoices
  cancelled before there was one. Invoices already marked overdue count as
  announced, so the first nightly email does not list them all again.
- Existing payments and customers are numbered per organisation in the order
  they were created, and the counters carry on from there.
- ``customers.balance`` is recomputed: until now it was only refreshed by a
  payment or a cancellation, not when an invoice was sent.
- New organisations number invoices INV-0001. An organisation that already
  has invoices and never chose a prefix keeps "IN", now as a stored setting.

Downgrade puts back the stored statuses as they stand on that day and drops
the numbers. "7 days" terms become "14 days", the nearest the previous
revision knows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c2e3f4b5d6"
down_revision: str | None = "9f0a1b2c3d4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TODAY = "(CURRENT_TIMESTAMP AT TIME ZONE 'Africa/Nairobi')::date"

# (table, column, prefix, reference_sequences key)
_NUMBERS = (
    ("payments", "payment_number", "PMT", "payment_number"),
    ("customers", "customer_code", "CUS", "customer_code"),
)


def _replace_check(table: str, name: str, condition: str) -> None:
    # Passed without op.f(), so the naming convention adds the same second
    # prefix these constraints were created with.
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def _number_existing(table: str, column: str, prefix: str, key: str) -> None:
    op.execute(
        f"""
        UPDATE {table} AS t
        SET {column} = '{prefix}-' || lpad(n.position::text,
                                           greatest(4, length(n.position::text)), '0')
        FROM (
            SELECT id, row_number() OVER (
                PARTITION BY owner_profile_id ORDER BY created_at, id
            ) AS position
            FROM {table}
        ) AS n
        WHERE t.id = n.id
        """
    )
    op.execute(
        f"""
        INSERT INTO reference_sequences (scope_key, last_value)
        SELECT owner_profile_id::text || ':' || '{key}', count(*)
        FROM {table} GROUP BY owner_profile_id
        """
    )


def _keep_invoice_prefix(prefix: str, new_default: str) -> None:
    """Store ``prefix`` where it was only the default and invoices use it.

    ``new_default`` need not be stored, so it is dropped from the overrides.
    """
    op.execute(
        f"""
        WITH changed AS (
            INSERT INTO organisation_settings (owner_profile_id, section, value)
            SELECT p.id, 'documents', json_build_object('invoice_prefix', '{prefix}')
            FROM owner_profiles p
            WHERE EXISTS (SELECT 1 FROM invoices i WHERE i.owner_profile_id = p.id)
            ON CONFLICT (owner_profile_id, section) DO UPDATE
            SET value = (excluded.value::jsonb
                         || organisation_settings.value::jsonb)::json
            WHERE NOT (organisation_settings.value::jsonb ? 'invoice_prefix')
            RETURNING owner_profile_id
        )
        UPDATE owner_profiles SET settings_version = settings_version + 1
        WHERE id IN (SELECT owner_profile_id FROM changed)
        """
    )
    op.execute(
        f"""
        UPDATE organisation_settings
        SET value = (value::jsonb - 'invoice_prefix')::json
        WHERE section = 'documents'
          AND value::jsonb ->> 'invoice_prefix' = '{new_default}'
        """
    )
    op.execute(
        "DELETE FROM organisation_settings "
        "WHERE section = 'documents' AND value::jsonb = '{}'::jsonb"
    )


def upgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")

    # Invoices
    op.add_column(
        "invoices",
        sa.Column(
            "canceled_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When invoice was cancelled (NULL if before this was recorded)",
        ),
    )
    op.add_column(
        "invoices",
        sa.Column(
            "overdue_notified_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the nightly overdue email covered this invoice",
        ),
    )
    op.execute(
        "UPDATE invoices SET overdue_notified_at = CURRENT_TIMESTAMP "
        "WHERE status = 'overdue'"
    )
    op.execute(
        """
        UPDATE invoices SET canceled_at = (
            SELECT max(a.created_at) FROM audit_events a
            WHERE a.entity_type = 'invoice' AND a.action = 'canceled'
              AND a.entity_id = invoices.id
        )
        WHERE status = 'canceled'
        """
    )
    op.execute(
        "UPDATE invoices SET status = 'sent' "
        "WHERE status IN ('partial', 'paid', 'overdue')"
    )
    _replace_check(
        "invoices",
        "ck_invoices_valid_status",
        "status IN ('draft', 'sent', 'canceled')",
    )
    op.alter_column(
        "invoices",
        "status",
        comment="draft | sent | canceled; paid, partial and overdue are derived",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'draft'"),
    )

    # Quotes
    op.execute(
        "UPDATE quotes SET status = "
        "CASE WHEN sent_at IS NOT NULL THEN 'sent' ELSE 'draft' END "
        "WHERE status = 'expired'"
    )
    _replace_check(
        "quotes",
        "ck_quotes_valid_status",
        "status IN ('draft', 'sent', 'approved', 'invoiced')",
    )
    op.alter_column(
        "quotes",
        "status",
        comment="draft | sent | approved | invoiced; expired is derived",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'draft'"),
    )

    # Payment and customer numbers
    op.add_column(
        "payments",
        sa.Column(
            "payment_number",
            sa.String(50),
            nullable=True,
            comment="System-generated payment number (e.g. PMT-0001)",
        ),
    )
    op.add_column(
        "customers",
        sa.Column(
            "customer_code",
            sa.String(50),
            nullable=True,
            comment="System-generated customer number (e.g. CUS-0001)",
        ),
    )
    for table, column, prefix, key in _NUMBERS:
        _number_existing(table, column, prefix, key)
        op.create_unique_constraint(
            f"uq_{table}_{column}", table, ["owner_profile_id", column]
        )

    # Payment terms
    _replace_check(
        "customer_billing_profiles",
        "ck_customer_billing_profiles_valid_payment_terms",
        "payment_terms IN "
        "('On receipt', '7 days', '14 days', '30 days', '45 days', '60 days')",
    )

    # Customer balances
    op.execute(
        """
        UPDATE customers SET balance = owed.amount
        FROM (
            SELECT c.id, greatest(coalesce(sum(i.balance_due), 0), 0) AS amount
            FROM customers c
            LEFT JOIN invoices i ON i.customer_id = c.id AND i.status = 'sent'
            GROUP BY c.id
        ) AS owed
        WHERE customers.id = owed.id AND customers.balance <> owed.amount
        """
    )

    _keep_invoice_prefix("IN", new_default="INV")


def downgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")

    _keep_invoice_prefix("INV", new_default="IN")

    op.execute(
        "UPDATE customer_billing_profiles SET payment_terms = '14 days' "
        "WHERE payment_terms = '7 days'"
    )
    op.execute(
        """
        UPDATE organisation_settings
        SET value = replace(value::text, '"7 days"', '"14 days"')::json
        WHERE section = 'money' AND value::text LIKE '%"7 days"%'
        """
    )
    _replace_check(
        "customer_billing_profiles",
        "ck_customer_billing_profiles_valid_payment_terms",
        "payment_terms IN ('On receipt', '14 days', '30 days', '45 days', '60 days')",
    )

    for table, column, _prefix, key in _NUMBERS:
        op.drop_constraint(f"uq_{table}_{column}", table, type_="unique")
        op.drop_column(table, column)
        op.execute(
            "DELETE FROM reference_sequences "
            f"WHERE split_part(scope_key, ':', 2) = '{key}'"
        )

    _replace_check(
        "quotes",
        "ck_quotes_valid_status",
        "status IN ('draft', 'sent', 'approved', 'invoiced', 'expired')",
    )
    op.execute(
        "UPDATE quotes SET status = 'expired', "
        "expired_at = coalesce(expired_at, CURRENT_TIMESTAMP) "
        f"WHERE status IN ('draft', 'sent') AND due_date < {_TODAY}"
    )
    op.alter_column(
        "quotes",
        "status",
        comment="Current quote status",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'draft'"),
    )

    _replace_check(
        "invoices",
        "ck_invoices_valid_status",
        "status IN ('draft', 'sent', 'partial', 'paid', 'overdue', 'canceled')",
    )
    op.execute(
        f"""
        UPDATE invoices SET status = CASE
            WHEN balance_due <= 0 THEN 'paid'
            WHEN due_date < {_TODAY} THEN 'overdue'
            WHEN amount_paid > 0 THEN 'partial'
            ELSE 'sent'
        END
        WHERE status = 'sent'
        """
    )
    op.alter_column(
        "invoices",
        "status",
        comment="Current invoice status",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'draft'"),
    )
    op.drop_column("invoices", "overdue_notified_at")
    op.drop_column("invoices", "canceled_at")
