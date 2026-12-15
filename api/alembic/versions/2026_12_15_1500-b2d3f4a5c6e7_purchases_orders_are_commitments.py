"""Purchases: orders are commitments, expenses are what is owed

Revision ID: b2d3f4a5c6e7
Revises: a1c2e3f4b5d6
Create Date: 2026-12-15 15:00:00.000000

Business Central handoff §3 and §4. No document total is changed.

Schema
- ``purchase_orders.status`` stores draft, pending, approved, sent or
  canceled. Receipts are recorded in ``purchase_order_receipts`` and
  ``purchase_order_receipt_lines``; order lines count what was received and
  billed. Orders take no payments, so ``purchase_order_payments`` and the
  paid, balance and ``converted_bill_id`` columns go.
- ``expenses.status`` stores pending or canceled; partial, paid and overdue
  are derived. Expenses gain a category, a description, the vendor's invoice
  number, a discount, document-level VAT and a link to the order they bill.
- ``expense_payments`` are vendor payments, with a number (VP-0001) and a
  method.
- Vendors gain a number (VEN-0001), a default category and payment terms.

Data
- An order with payments becomes one expense for the order's full total,
  billing every line of it. Its payments move onto that expense with their
  dates, references, notes, files and, when paid in another currency, the
  original amount and rate. The order itself goes back to "sent".
- Such an expense may repeat one that was typed in by hand. Likely repeats
  (same vendor, currency and total, or the same payment reference) are
  logged and kept in the new expense's audit trail. None are removed.
- Orders without payments are not payables: they leave what vendors are owed.
- Existing payments and vendors are numbered in the order they were created.

The upgrade stops, changing nothing, when an order's payments do not agree
with its status or paid amount, or when a converted bill is recorded.

The downgrade restores the orders' payments. It stops, changing nothing, once
anything is recorded that the previous revision has no place for.
"""

import json
import logging
import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

log = logging.getLogger("alembic.runtime.migration")

revision: str = "b2d3f4a5c6e7"
down_revision: str | None = "a1c2e3f4b5d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TODAY = "(CURRENT_TIMESTAMP AT TIME ZONE 'Africa/Nairobi')::date"
_CONVERTED = "converted_from_purchase_order"

_CATEGORIES = (
    "Software & licences",
    "Cloud & hosting",
    "Hardware",
    "Internet & telecoms",
    "Rent & utilities",
    "Professional fees",
    "Office supplies",
    "Travel",
    "Marketing",
    "Other",
)
_METHODS = ("cash", "bank_transfer", "check", "card", "mobile_money", "other")

# (table, column, prefix, reference_sequences key)
_NUMBERS = (
    ("expense_payments", "payment_number", "VP", "vendor_payment_number"),
    ("vendors", "vendor_code", "VEN", "vendor_code"),
)

_POLICY = "organisation_isolation"
_POLICY_EXPRESSION = (
    "current_setting('app.rls_bypass', true) = 'on' "
    "OR owner_profile_id = NULLIF(current_setting('app.current_org', true), '')::uuid"
)


def _items_summary(lines: str, parent: str) -> str:
    """SQL for "first item and 2 more items" over a document's lines."""
    return f"""
        coalesce((
            SELECT CASE count(*)
                WHEN 0 THEN ''
                WHEN 1 THEN min(l.item_name)
                ELSE (array_agg(l.item_name ORDER BY l.line_number))[1]
                     || ' and ' || (count(*) - 1) || ' more item'
                     || CASE count(*) WHEN 2 THEN '' ELSE 's' END
            END
            FROM {lines} l WHERE l.{parent}
        ), '')
    """


_EXPENSE_SUMMARY = _items_summary("expense_line_items", "expense_id = expenses.id")


def _in(column: str, values: Iterable[str]) -> str:
    return f"{column} IN ({', '.join(f"'{value}'" for value in values)})"


def _replace_check(table: str, name: str, condition: str) -> None:
    # Passed without op.f(), so the naming convention adds the same second
    # prefix these constraints were created with.
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def _stop(problem: str, rows: Iterable[str], advice: str) -> None:
    """Abort the migration if ``rows`` names any record."""
    names = list(rows)
    if not names:
        return
    shown = ", ".join(names[:20])
    more = f" and {len(names) - 20} more" if len(names) > 20 else ""
    raise RuntimeError(
        f"{revision} stopped and changed nothing. {problem}: {shown}{more}. {advice}"
    )


def _names(sql: str) -> list[str]:
    return [str(row[0]) for row in op.get_bind().execute(sa.text(sql))]


def _timestamp(table: str, name: str, comment: str) -> None:
    op.add_column(
        table,
        sa.Column(name, sa.DateTime(timezone=True), nullable=True, comment=comment),
    )


def _user(table: str, name: str, comment: str) -> None:
    op.add_column(
        table,
        sa.Column(name, postgresql.UUID(as_uuid=True), nullable=True, comment=comment),
    )


def _category(table: str, comment: str) -> None:
    op.add_column(
        table,
        sa.Column(
            "category",
            sa.String(50),
            nullable=False,
            server_default=sa.text("'Other'"),
            comment=comment,
        ),
    )
    op.create_check_constraint(
        f"ck_{table}_valid_category", table, _in("category", _CATEGORIES)
    )


def _discount(table: str) -> None:
    op.add_column(
        table,
        sa.Column(
            "discount_percentage",
            sa.Numeric(5, 2),
            nullable=True,
            comment="Discount percentage 0-100 on the subtotal",
        ),
    )
    op.create_check_constraint(
        f"ck_{table}_discount_range",
        table,
        "discount_percentage IS NULL OR "
        "(discount_percentage >= 0 AND discount_percentage <= 100)",
    )


# Upgrade


def _check_orders() -> None:
    """Refuse orders whose payments, status and paid amount disagree."""
    _stop(
        "Draft purchase orders have payments",
        _names(
            "SELECT po_reference FROM purchase_orders o WHERE status = 'draft' "
            "AND EXISTS (SELECT 1 FROM purchase_order_payments p WHERE p.po_id = o.id) "
            "ORDER BY 1"
        ),
        "Mark them as sent, or remove the payments, then run it again.",
    )
    _stop(
        "Purchase orders are marked paid without a payment",
        _names(
            "SELECT po_reference FROM purchase_orders o WHERE status = 'paid' "
            "AND NOT EXISTS "
            "(SELECT 1 FROM purchase_order_payments p WHERE p.po_id = o.id) ORDER BY 1"
        ),
        "Record how they were paid, or set them back to sent, then run it again.",
    )
    _stop(
        "Payments of these purchase orders do not add up to their paid amount",
        _names(
            "SELECT o.po_reference FROM purchase_orders o "
            "LEFT JOIN purchase_order_payments p ON p.po_id = o.id "
            "GROUP BY o.id, o.po_reference, o.amount_paid "
            "HAVING o.amount_paid <> "
            "coalesce(sum(round(p.amount * p.exchange_rate, 2)), 0) ORDER BY 1"
        ),
        "Correct the paid amount or the payments, then run it again.",
    )
    _stop(
        "Payments of these purchase orders come to nothing in the order's currency",
        _names(
            "SELECT DISTINCT o.po_reference FROM purchase_orders o "
            "JOIN purchase_order_payments p ON p.po_id = o.id "
            "WHERE round(p.amount * p.exchange_rate, 2) = 0 ORDER BY 1"
        ),
        "Correct their exchange rates, then run it again.",
    )
    _stop(
        "Purchase orders name a converted bill, which no table holds",
        _names(
            "SELECT po_reference FROM purchase_orders "
            "WHERE converted_bill_id IS NOT NULL ORDER BY 1"
        ),
        "Clear converted_bill_id once you know what it refers to, then run it again.",
    )


class _Numbers:
    """Hands out expense numbers and references, carrying on from the counters.

    The insert triggers on ``expenses`` move the counters along.
    """

    def __init__(self) -> None:
        self._bind = op.get_bind()
        self._day = datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d")
        self._next: dict[tuple[str, str], int] = {}
        self._prefixes: dict[str, str] = {}

    def _take(self, organisation: str, column: str, key: str, prefix: str) -> int:
        slot = (organisation, key)
        if slot not in self._next:
            self._next[slot] = self._bind.execute(
                sa.text(
                    f"""
                    SELECT greatest(
                        coalesce((SELECT last_value FROM reference_sequences
                                  WHERE scope_key = :scope), 0),
                        coalesce((
                            SELECT max(substring({column} FROM '[0-9]+$')::bigint)
                            FROM expenses
                            WHERE owner_profile_id = CAST(:org AS uuid)
                              AND {column} ~ ('^' || :prefix || '-[0-9]+$')
                        ), 0)
                    )
                    """
                ),
                {
                    "scope": f"{organisation}:{key}",
                    "org": organisation,
                    "prefix": prefix,
                },
            ).scalar_one()
        self._next[slot] += 1
        return self._next[slot]

    def _prefix(self, organisation: str) -> str:
        if organisation not in self._prefixes:
            stored = self._bind.execute(
                sa.text(
                    "SELECT value::jsonb ->> 'expense_prefix' "
                    "FROM organisation_settings "
                    "WHERE owner_profile_id = CAST(:org AS uuid) "
                    "AND section = 'documents'"
                ),
                {"org": organisation},
            ).scalar()
            self._prefixes[organisation] = stored or "EXP"
        return self._prefixes[organisation]

    def number(self, organisation: str) -> str:
        prefix = f"EXP-{self._day}"
        value = self._take(
            organisation, "expense_number", f"expense_number_{prefix}", prefix
        )
        return f"{prefix}-{value:03d}"

    def reference(self, organisation: str) -> str:
        prefix = self._prefix(organisation)
        value = self._take(
            organisation, "expense_reference", "expense_reference_gen", prefix
        )
        return f"{prefix}-{value:04d}"


def _possible_duplicates(bind: Any) -> dict[str, list[str]]:
    """Expenses that may already record an order about to be converted."""
    found: dict[str, list[str]] = defaultdict(list)
    for row in bind.execute(
        sa.text(
            """
            SELECT o.id::text AS po_id, e.expense_reference
            FROM purchase_orders o
            JOIN expenses e ON e.vendor_id = o.vendor_id AND e.status <> 'canceled'
            WHERE EXISTS (
                      SELECT 1 FROM purchase_order_payments p WHERE p.po_id = o.id)
              AND ((e.currency = o.currency AND e.total_due = o.total)
                   OR EXISTS (
                       SELECT 1
                       FROM purchase_order_payments p
                       JOIN expense_payments x ON x.expense_id = e.id
                           AND lower(btrim(x.reference)) = lower(btrim(p.reference))
                       WHERE p.po_id = o.id AND btrim(p.reference) <> ''))
            ORDER BY o.po_reference, e.expense_reference
            """
        )
    ):
        found[row.po_id].append(row.expense_reference)
    return found


def _convert_paid_orders() -> None:
    """Turn each order with payments into an expense that carries them."""
    bind = op.get_bind()
    duplicates = _possible_duplicates(bind)
    numbers = _Numbers()
    orders = bind.execute(
        sa.text(
            f"""
            SELECT o.id::text AS id, o.owner_profile_id::text AS org, o.po_reference,
                   left({_items_summary("purchase_order_line_items", "po_id = o.id")},
                        500) AS summary
            FROM purchase_orders o
            WHERE EXISTS (
                SELECT 1 FROM purchase_order_payments p WHERE p.po_id = o.id)
            ORDER BY o.created_at, o.id
            """
        )
    ).all()
    for order in orders:
        expense = str(uuid.uuid4())
        ids = {"po": order.id, "expense": expense}
        reference = numbers.reference(order.org)
        bind.execute(
            sa.text(
                """
                INSERT INTO expenses (
                    id, owner_profile_id, expense_number, expense_reference, vendor_id,
                    purchase_order_id, description, expense_date, due_date, status,
                    currency, is_recurring, subtotal, vat_enabled, vat_rate, tax_total,
                    total_due, amount_paid, balance_due, notes, created_at, updated_at,
                    paid_at, created_by, version)
                SELECT CAST(:expense AS uuid), owner_profile_id, :number, :reference,
                    vendor_id, id, :description, order_date,
                    coalesce(delivery_date, order_date), 'pending', currency,
                    is_recurring, subtotal, vat_enabled, vat_rate, tax_total, total,
                    amount_paid, total - amount_paid, notes, created_at,
                    CURRENT_TIMESTAMP, paid_at, created_by, 1
                FROM purchase_orders WHERE id = CAST(:po AS uuid)
                """
            ),
            {
                **ids,
                "number": numbers.number(order.org),
                "reference": reference,
                "description": " · ".join(
                    filter(None, (order.po_reference, order.summary))
                ),
            },
        )
        for statement in _CARRY_OVER:
            bind.execute(sa.text(statement), ids)

        repeats = duplicates.get(order.id, [])
        bind.execute(
            sa.text(
                """
                INSERT INTO audit_events
                    (id, entity_type, entity_id, action, after, owner_profile_id)
                VALUES (gen_random_uuid(), 'expense', CAST(:expense AS uuid), :action,
                        CAST(:after AS json), CAST(:org AS uuid))
                """
            ),
            {
                "expense": expense,
                "org": order.org,
                "action": _CONVERTED,
                "after": json.dumps(
                    {
                        "purchase_order_id": order.id,
                        "po_reference": order.po_reference,
                        "possible_duplicates": repeats,
                    }
                ),
            },
        )
        log.info(
            "purchases: organisation %s: %s became expense %s",
            order.org,
            order.po_reference,
            reference,
        )
        if repeats:
            log.warning(
                "purchases: organisation %s: expense %s (from %s) may repeat %s",
                order.org,
                reference,
                order.po_reference,
                ", ".join(repeats),
            )


# What moves from an order to its new expense, in an order the keys allow.
_CARRY_OVER = (
    """
    INSERT INTO expense_line_items (
        id, owner_profile_id, expense_id, po_line_id, line_number, item_name,
        description, quantity, unit_price, line_total, tax_type, taxable_value,
        tax_amount, created_at, updated_at)
    SELECT gen_random_uuid(), l.owner_profile_id, CAST(:expense AS uuid), l.id,
        l.line_number, l.item_name, l.description, l.quantity, l.unit_price,
        l.line_total, l.tax_type,
        CASE WHEN o.vat_enabled THEN NULL ELSE l.line_total END, l.tax_amount,
        l.created_at, CURRENT_TIMESTAMP
    FROM purchase_order_line_items l JOIN purchase_orders o ON o.id = l.po_id
    WHERE l.po_id = CAST(:po AS uuid)
    """,
    "UPDATE purchase_order_line_items SET quantity_billed = quantity "
    "WHERE po_id = CAST(:po AS uuid)",
    # Proof of payment goes with the payments, under the same id and file.
    """
    INSERT INTO expense_documents (
        id, owner_profile_id, expense_id, document_type, filename, file_size_bytes,
        mime_type, storage_key, source, uploaded_at, uploaded_by)
    SELECT d.id, d.owner_profile_id, CAST(:expense AS uuid), d.document_type,
        d.filename, d.file_size_bytes, d.mime_type, d.storage_key, d.source,
        d.uploaded_at, d.uploaded_by
    FROM purchase_order_documents d
    WHERE d.po_id = CAST(:po AS uuid) AND (
        d.payment_id IS NOT NULL OR d.id IN (
            SELECT document_id FROM purchase_order_payments
            WHERE po_id = CAST(:po AS uuid)))
    """,
    """
    INSERT INTO expense_payments (
        id, owner_profile_id, expense_id, payment_method, amount, payment_date,
        reference, invoice_number, original_amount, original_currency,
        exchange_rate, notes, document_id, created_at, recorded_by)
    SELECT p.id, p.owner_profile_id, CAST(:expense AS uuid), 'other',
        round(p.amount * p.exchange_rate, 2), p.payment_date, p.reference,
        p.invoice_number,
        CASE WHEN f.kept THEN p.amount END,
        CASE WHEN f.kept THEN p.currency END,
        CASE WHEN f.kept THEN p.exchange_rate END,
        p.notes, p.document_id, p.created_at, p.recorded_by
    FROM purchase_order_payments p
    JOIN purchase_orders o ON o.id = p.po_id
    CROSS JOIN LATERAL (
        SELECT p.currency <> o.currency OR p.exchange_rate <> 1 AS kept) f
    WHERE p.po_id = CAST(:po AS uuid)
    """,
    """
    UPDATE expense_documents d SET payment_id = coalesce(
        (SELECT o.payment_id FROM purchase_order_documents o WHERE o.id = d.id),
        (SELECT p.id FROM expense_payments p
         WHERE p.document_id = d.id ORDER BY p.created_at LIMIT 1))
    WHERE d.expense_id = CAST(:expense AS uuid)
    """,
    "UPDATE purchase_order_payments SET document_id = NULL "
    "WHERE po_id = CAST(:po AS uuid)",
    "DELETE FROM purchase_order_documents WHERE id IN ("
    "SELECT id FROM expense_documents WHERE expense_id = CAST(:expense AS uuid))",
)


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


def _upgrade_vendors() -> None:
    op.add_column(
        "vendors",
        sa.Column(
            "vendor_code",
            sa.String(50),
            nullable=True,
            comment="System-generated vendor number (e.g. VEN-0001)",
        ),
    )
    _category("vendors", "Default category of purchases from this vendor")
    op.add_column(
        "vendors",
        sa.Column(
            "payment_terms_days",
            sa.Integer(),
            nullable=True,
            comment="Days a bill is due in; NULL uses the organisation's setting",
        ),
    )
    op.create_check_constraint(
        "ck_vendors_payment_terms_range",
        "vendors",
        "payment_terms_days IS NULL OR payment_terms_days BETWEEN 0 AND 365",
    )


def _upgrade_order_columns() -> None:
    op.add_column(
        "purchase_orders",
        sa.Column(
            "vendor_reference",
            sa.String(200),
            nullable=True,
            comment="The vendor's quote number",
        ),
    )
    _discount("purchase_orders")
    _timestamp("purchase_orders", "submitted_at", "When it was submitted for approval")
    _user("purchase_orders", "submitted_by", "User who submitted it")
    _timestamp(
        "purchase_orders",
        "approved_at",
        "When it was approved (NULL if sent before approvals)",
    )
    _user("purchase_orders", "approved_by", "User who approved it")
    _timestamp("purchase_orders", "canceled_at", "When it was cancelled")
    for name, comment in (
        ("quantity_received", "Received so far (sum of the receipts)"),
        ("quantity_billed", "On expenses that are not cancelled"),
    ):
        op.add_column(
            "purchase_order_line_items",
            sa.Column(
                name,
                sa.Numeric(10, 2),
                nullable=False,
                server_default=sa.text("0"),
                comment=comment,
            ),
        )
        op.create_check_constraint(
            f"ck_po_line_items_{name.removeprefix('quantity_')}_range",
            "purchase_order_line_items",
            f"{name} >= 0 AND {name} <= quantity",
        )


def _create_receipts() -> None:
    def keys(table: str) -> list[sa.Column]:
        return [
            sa.Column(
                "id",
                postgresql.UUID(as_uuid=True),
                server_default=sa.text("gen_random_uuid()"),
                primary_key=True,
                nullable=False,
            ),
            sa.Column(
                "owner_profile_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey(
                    "owner_profiles.id",
                    name=op.f(f"fk_{table}_owner_profile_id_owner_profiles"),
                ),
                nullable=False,
                comment="Organisation this row belongs to",
            ),
        ]

    op.create_table(
        "purchase_order_receipts",
        *keys("purchase_order_receipts"),
        sa.Column(
            "po_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_orders.id",
                name=op.f("fk_purchase_order_receipts_po_id_purchase_orders"),
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "received_on",
            sa.Date(),
            nullable=False,
            comment="Day the goods or services arrived",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "recorded_by",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="User who recorded it",
        ),
    )
    op.create_table(
        "purchase_order_receipt_lines",
        *keys("purchase_order_receipt_lines"),
        sa.Column(
            "receipt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_order_receipts.id",
                name="fk_po_receipt_lines_receipt_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "po_line_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_order_line_items.id",
                name="fk_po_receipt_lines_po_line_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("quantity", sa.Numeric(10, 2), nullable=False),
        sa.CheckConstraint(
            "quantity > 0", name="ck_po_receipt_lines_quantity_positive"
        ),
        sa.UniqueConstraint(
            "receipt_id", "po_line_id", name="uq_po_receipt_lines_receipt_line"
        ),
    )
    op.create_index(
        "ix_purchase_order_receipts_po_id", "purchase_order_receipts", ["po_id"]
    )
    op.create_index(
        "ix_purchase_order_receipt_lines_po_line_id",
        "purchase_order_receipt_lines",
        ["po_line_id"],
    )
    for table in ("purchase_order_receipts", "purchase_order_receipt_lines"):
        op.create_index(
            op.f(f"ix_{table}_owner_profile_id"), table, ["owner_profile_id"]
        )
        _row_security(table)


def _row_security(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {_POLICY} ON {table} "
        f"USING ({_POLICY_EXPRESSION}) WITH CHECK ({_POLICY_EXPRESSION})"
    )


def _upgrade_expense_columns() -> None:
    op.add_column(
        "expenses",
        sa.Column(
            "purchase_order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_orders.id",
                name=op.f("fk_expenses_purchase_order_id_purchase_orders"),
                ondelete="RESTRICT",
            ),
            nullable=True,
            comment="Purchase order this expense bills, if any",
        ),
    )
    op.create_index("ix_expenses_purchase_order_id", "expenses", ["purchase_order_id"])
    op.add_column(
        "expenses",
        sa.Column(
            "vendor_reference",
            sa.String(200),
            nullable=True,
            comment="The vendor's own invoice number",
        ),
    )
    _category("expenses", "What the purchase is for")
    op.add_column(
        "expenses",
        sa.Column(
            "description",
            sa.String(600),
            nullable=False,
            server_default=sa.text("''"),
            comment="Short description, e.g. Internet, December",
        ),
    )
    _discount("expenses")
    op.add_column(
        "expenses",
        sa.Column(
            "vat_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="VAT charged once on the discounted subtotal, not per line",
        ),
    )
    op.add_column(
        "expenses",
        sa.Column(
            "vat_rate",
            sa.Numeric(5, 4),
            nullable=True,
            comment="Document-level VAT rate as a fraction (e.g. 0.1600)",
        ),
    )
    op.create_check_constraint(
        "ck_expenses_vat_rate_range",
        "expenses",
        "vat_rate IS NULL OR (vat_rate >= 0 AND vat_rate <= 1)",
    )
    op.create_check_constraint(
        "ck_expenses_vat_rate_present_when_enabled",
        "expenses",
        "vat_enabled = false OR vat_rate IS NOT NULL",
    )
    _timestamp(
        "expenses",
        "canceled_at",
        "When it was cancelled (NULL if before this was recorded)",
    )

    op.add_column(
        "expense_line_items",
        sa.Column(
            "po_line_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_order_line_items.id",
                name="fk_expense_line_items_po_line_id",
                ondelete="RESTRICT",
            ),
            nullable=True,
            comment="Purchase order line this line bills",
        ),
    )
    op.create_index(
        "ix_expense_line_items_po_line_id", "expense_line_items", ["po_line_id"]
    )
    op.add_column(
        "expense_line_items",
        sa.Column(
            "taxable_value",
            sa.Numeric(15, 2),
            nullable=True,
            comment="Post-discount taxable base of this line",
        ),
    )
    op.create_check_constraint(
        "ck_expense_line_items_taxable_value_non_negative",
        "expense_line_items",
        "taxable_value IS NULL OR taxable_value >= 0",
    )


def _upgrade_payment_columns() -> None:
    for column in (
        sa.Column(
            "payment_number",
            sa.String(50),
            nullable=True,
            comment="System-generated vendor payment number (e.g. VP-0001)",
        ),
        sa.Column(
            "payment_method",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'other'"),
            comment="How it was paid; 'other' for payments older than this column",
        ),
        sa.Column(
            "invoice_number",
            sa.String(200),
            nullable=True,
            comment="Vendor invoice number(s) noted on a former purchase order payment",
        ),
        sa.Column(
            "original_amount",
            sa.Numeric(15, 2),
            nullable=True,
            comment="Amount as paid, when that was in another currency",
        ),
        sa.Column(
            "original_currency",
            sa.String(3),
            nullable=True,
            comment="Currency it was paid in, when not the expense's",
        ),
        sa.Column(
            "exchange_rate",
            sa.Numeric(18, 8),
            nullable=True,
            comment="Rate from the original currency to the expense's",
        ),
    ):
        op.add_column("expense_payments", column)
    op.create_check_constraint(
        "ck_expense_payments_valid_method",
        "expense_payments",
        _in("payment_method", _METHODS),
    )
    op.create_check_constraint(
        "ck_expense_payments_original_complete",
        "expense_payments",
        "num_nonnulls(original_amount, original_currency, exchange_rate) IN (0, 3)",
    )

    op.add_column(
        "expense_documents",
        sa.Column(
            "payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "expense_payments.id",
                name="fk_expense_documents_payment_id",
                ondelete="SET NULL",
            ),
            nullable=True,
            comment="Vendor payment this document is proof of, if any",
        ),
    )
    op.create_index(
        "ix_expense_documents_payment_id", "expense_documents", ["payment_id"]
    )
    op.add_column(
        "expense_documents",
        sa.Column(
            "document_type",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'other'"),
            comment="invoice (the bill), pop (proof of payment) or other",
        ),
    )
    op.create_check_constraint(
        "ck_expense_documents_valid_document_type",
        "expense_documents",
        _in("document_type", ("invoice", "pop", "other")),
    )


def upgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    _check_orders()

    _upgrade_vendors()
    _upgrade_order_columns()
    _create_receipts()
    _upgrade_expense_columns()
    _upgrade_payment_columns()

    # Expenses already there
    op.execute(
        """
        UPDATE expenses SET canceled_at = (
            SELECT max(a.created_at) FROM audit_events a
            WHERE a.entity_type = 'expense' AND a.entity_id = expenses.id
              AND a.after::jsonb ->> 'status' = 'canceled'
        )
        WHERE status = 'canceled'
        """
    )
    op.execute("UPDATE expenses SET status = 'pending' WHERE status <> 'canceled'")
    op.execute(f"UPDATE expenses SET description = left({_EXPENSE_SUMMARY}, 600)")
    op.execute("UPDATE expense_line_items SET taxable_value = line_total")
    op.execute(
        "UPDATE expense_documents d SET payment_id = p.id, document_type = 'pop' "
        "FROM expense_payments p WHERE p.document_id = d.id"
    )

    _convert_paid_orders()

    for table, column, prefix, key in _NUMBERS:
        _number_existing(table, column, prefix, key)
        op.create_unique_constraint(
            f"uq_{table}_{column}", table, ["owner_profile_id", column]
        )

    _replace_check(
        "expenses", "ck_expenses_valid_status", _in("status", ("pending", "canceled"))
    )
    op.alter_column(
        "expenses",
        "status",
        comment="pending | canceled; partial, paid and overdue are derived",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'pending'"),
    )

    # Orders stop holding money
    op.execute("UPDATE purchase_orders SET status = 'sent' WHERE status = 'paid'")
    _replace_check(
        "purchase_orders",
        "ck_purchase_orders_valid_status",
        _in("status", ("draft", "pending", "approved", "sent", "canceled")),
    )
    op.alter_column(
        "purchase_orders",
        "status",
        comment="draft | pending | approved | sent | canceled; receipts are derived",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'draft'"),
    )
    op.drop_column("purchase_order_documents", "payment_id")
    op.drop_table("purchase_order_payments")
    for column in ("amount_paid", "balance_due", "paid_at", "converted_bill_id"):
        op.drop_column("purchase_orders", column)


# Downgrade

_IS_CONVERTED = (
    "EXISTS (SELECT 1 FROM audit_events a WHERE a.entity_type = 'expense' "
    f"AND a.entity_id = expenses.id AND a.action = '{_CONVERTED}')"
)

# (what the previous revision cannot hold, query naming the records)
_NO_PLACE_FOR = (
    (
        "Purchase orders that are pending, approved or cancelled, or that have an "
        "approval, a discount or a vendor quote number",
        "SELECT po_reference FROM purchase_orders "
        "WHERE status NOT IN ('draft', 'sent') OR submitted_at IS NOT NULL "
        "OR approved_at IS NOT NULL OR discount_percentage IS NOT NULL "
        "OR vendor_reference IS NOT NULL ORDER BY 1",
    ),
    (
        "Purchase orders with deliveries",
        "SELECT DISTINCT o.po_reference FROM purchase_orders o "
        "JOIN purchase_order_receipts r ON r.po_id = o.id ORDER BY 1",
    ),
    (
        "Expenses with a category, discount, vendor invoice number, document VAT, "
        "own description or purchase order",
        "SELECT expense_reference FROM expenses WHERE "
        "category <> 'Other' OR discount_percentage IS NOT NULL "
        "OR vendor_reference IS NOT NULL "
        f"OR (NOT {_IS_CONVERTED} AND (purchase_order_id IS NOT NULL OR vat_enabled "
        f"OR description <> left({_EXPENSE_SUMMARY}, 600))) ORDER BY 1",
    ),
    (
        "Expenses made from a purchase order and changed since",
        "SELECT expense_reference FROM expenses "
        "JOIN purchase_orders o ON o.id = expenses.purchase_order_id "
        f"WHERE {_IS_CONVERTED} AND (expenses.status = 'canceled' "
        "OR expenses.total_due <> o.total OR expenses.vendor_id <> o.vendor_id "
        "OR expenses.currency <> o.currency OR expenses.notes IS DISTINCT FROM o.notes "
        "OR expenses.expense_date <> o.order_date) ORDER BY 1",
    ),
    (
        "Vendor payments with a method",
        "SELECT payment_number FROM expense_payments "
        "WHERE payment_method <> 'other' ORDER BY 1",
    ),
    (
        "Vendors with a category or payment terms",
        "SELECT vendor_name FROM vendors "
        "WHERE category <> 'Other' OR payment_terms_days IS NOT NULL ORDER BY 1",
    ),
)


def _restore_order_payments() -> None:
    op.create_table(
        "purchase_order_payments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "owner_profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "owner_profiles.id",
                name=op.f("fk_purchase_order_payments_owner_profile_id_owner_profiles"),
            ),
            nullable=False,
        ),
        sa.Column(
            "po_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_orders.id",
                name=op.f("fk_purchase_order_payments_po_id_purchase_orders"),
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("reference", sa.String(200), nullable=True),
        sa.Column("invoice_number", sa.String(200), nullable=True),
        sa.Column(
            "currency",
            sa.String(3),
            server_default=sa.text("'KES'"),
            nullable=False,
        ),
        sa.Column(
            "exchange_rate",
            sa.Numeric(18, 8),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_order_documents.id",
                name=op.f(
                    "fk_purchase_order_payments_document_id_purchase_order_documents"
                ),
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("recorded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_po_payments_amount_positive"),
        sa.CheckConstraint(
            "exchange_rate > 0", name="ck_po_payments_exchange_rate_positive"
        ),
        sa.CheckConstraint(
            _in("currency", ("KES", "USD")), name="ck_po_payments_valid_currency"
        ),
    )
    for column in ("po_id", "payment_date", "owner_profile_id"):
        op.create_index(
            op.f(f"ix_purchase_order_payments_{column}"),
            "purchase_order_payments",
            [column],
        )
    _row_security("purchase_order_payments")
    op.add_column(
        "purchase_order_documents",
        sa.Column(
            "payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "purchase_order_payments.id",
                name="fk_po_documents_payment_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_purchase_order_documents_payment_id",
        "purchase_order_documents",
        ["payment_id"],
    )

    for statement in (
        f"CREATE TEMPORARY TABLE converted ON COMMIT DROP AS "
        f"SELECT id, purchase_order_id AS po_id FROM expenses WHERE {_IS_CONVERTED}",
        """
        INSERT INTO purchase_order_documents (
            id, owner_profile_id, po_id, document_type, filename, file_size_bytes,
            mime_type, storage_key, source, uploaded_at, uploaded_by)
        SELECT d.id, d.owner_profile_id, c.po_id, d.document_type, d.filename,
            d.file_size_bytes, d.mime_type, d.storage_key, d.source, d.uploaded_at,
            d.uploaded_by
        FROM expense_documents d JOIN converted c ON c.id = d.expense_id
        """,
        """
        INSERT INTO purchase_order_payments (
            id, owner_profile_id, po_id, amount, payment_date, reference,
            invoice_number, currency, exchange_rate, notes, document_id, created_at,
            recorded_by)
        SELECT p.id, p.owner_profile_id, c.po_id, coalesce(p.original_amount, p.amount),
            p.payment_date, p.reference, p.invoice_number,
            coalesce(p.original_currency, o.currency), coalesce(p.exchange_rate, 1),
            p.notes, p.document_id, p.created_at, p.recorded_by
        FROM expense_payments p JOIN converted c ON c.id = p.expense_id
        JOIN purchase_orders o ON o.id = c.po_id
        """,
        """
        UPDATE purchase_order_documents o SET payment_id = d.payment_id
        FROM expense_documents d WHERE d.id = o.id
        """,
        """
        UPDATE purchase_orders o SET amount_paid = e.amount_paid, paid_at = e.paid_at,
            status = CASE WHEN e.balance_due <= 0 THEN 'paid' ELSE o.status END
        FROM expenses e JOIN converted c ON c.id = e.id WHERE o.id = c.po_id
        """,
        "DELETE FROM audit_events WHERE entity_type = 'expense' "
        f"AND action = '{_CONVERTED}'",
        "DELETE FROM expenses WHERE id IN (SELECT id FROM converted)",
        "UPDATE purchase_orders SET balance_due = total - amount_paid",
    ):
        op.execute(statement)


def downgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    for what, query in _NO_PLACE_FOR:
        _stop(
            f"{what} cannot be kept by the previous revision",
            _names(query),
            "Restore a backup from before the upgrade instead.",
        )

    _replace_check(
        "purchase_orders",
        "ck_purchase_orders_valid_status",
        _in("status", ("draft", "sent", "paid")),
    )
    op.alter_column(
        "purchase_orders",
        "status",
        comment="Current lifecycle status",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'draft'"),
    )
    for column in ("amount_paid", "balance_due"):
        op.add_column(
            "purchase_orders",
            sa.Column(
                column,
                sa.Numeric(15, 2),
                server_default=sa.text("0.00"),
                nullable=False,
            ),
        )
    op.create_check_constraint(
        "ck_purchase_orders_amount_paid_non_negative",
        "purchase_orders",
        "amount_paid >= 0",
    )
    _timestamp("purchase_orders", "paid_at", "When the PO was fully settled")
    _user("purchase_orders", "converted_bill_id", "Bill produced by Convert-to-Bill")
    op.create_index(
        op.f("ix_purchase_orders_converted_bill_id"),
        "purchase_orders",
        ["converted_bill_id"],
    )
    _restore_order_payments()

    _replace_check(
        "expenses",
        "ck_expenses_valid_status",
        _in("status", ("pending", "paid", "overdue", "canceled")),
    )
    op.execute(
        f"""
        UPDATE expenses SET status = CASE
            WHEN balance_due <= 0 THEN 'paid'
            WHEN due_date < {_TODAY} THEN 'overdue'
            ELSE 'pending'
        END
        WHERE status = 'pending'
        """
    )
    op.alter_column(
        "expenses",
        "status",
        comment="Current lifecycle status",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_server_default=sa.text("'pending'"),
    )

    # Dropping a column drops its checks, keys and indexes with it.
    for table, columns in (
        ("expense_documents", ("payment_id", "document_type")),
        (
            "expense_payments",
            (
                "payment_number",
                "payment_method",
                "invoice_number",
                "original_amount",
                "original_currency",
                "exchange_rate",
            ),
        ),
        ("expense_line_items", ("po_line_id", "taxable_value")),
        (
            "expenses",
            (
                "purchase_order_id",
                "vendor_reference",
                "category",
                "description",
                "discount_percentage",
                "vat_enabled",
                "vat_rate",
                "canceled_at",
            ),
        ),
        ("purchase_order_receipt_lines", None),
        ("purchase_order_receipts", None),
        ("purchase_order_line_items", ("quantity_received", "quantity_billed")),
        (
            "purchase_orders",
            (
                "vendor_reference",
                "discount_percentage",
                "submitted_at",
                "submitted_by",
                "approved_at",
                "approved_by",
                "canceled_at",
            ),
        ),
        ("vendors", ("vendor_code", "category", "payment_terms_days")),
    ):
        if columns is None:
            op.drop_table(table)
            continue
        for column in columns:
            op.drop_column(table, column)
    for _table, _column, _prefix, key in _NUMBERS:
        op.execute(
            "DELETE FROM reference_sequences "
            f"WHERE split_part(scope_key, ':', 2) = '{key}'"
        )
