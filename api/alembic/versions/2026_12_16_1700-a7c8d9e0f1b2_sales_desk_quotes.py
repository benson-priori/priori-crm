"""Sales Desk quotes

Revision ID: a7c8d9e0f1b2
Revises: f6b7c8d9e0a1
Create Date: 2026-12-16 17:00:00.000000

Adds sales_quotes and sales_quote_lines, empty. Quotes made on a deal before
this stay the Business Central quotes they are, still linked to their deal.

The downgrade drops the Sales Desk quotes and logs each one. The Business
Central quotes synced from them stay.
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7c8d9e0f1b2"
down_revision: str | None = "f6b7c8d9e0a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

_UUID = postgresql.UUID(as_uuid=True)
_NOW = sa.text("CURRENT_TIMESTAMP")
_MONEY = sa.Numeric(15, 2)

_POLICY = (
    "current_setting('app.rls_bypass', true) = 'on' OR owner_profile_id = "
    "NULLIF(current_setting('app.current_org', true), '')::uuid"
)


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_quotes_owner_id", "quotes", ["owner_profile_id", "id"]
    )
    op.create_table(
        "sales_quotes",
        *_id_and_organisation("sales_quotes"),
        sa.Column(
            "quote_number",
            sa.String(50),
            nullable=False,
            comment="QTE-YYYYMMDD-NNN, from the same sequence as Business Central",
        ),
        sa.Column("deal_id", _UUID, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("quote_date", sa.Date, nullable=False),
        sa.Column("valid_until", sa.Date, nullable=False),
        sa.Column(
            "status", sa.String(20), nullable=False, server_default=sa.text("'draft'")
        ),
        sa.Column(
            "annual_discount_pct",
            sa.Numeric(5, 2),
            nullable=False,
            comment="Discount for annual billing when the draft was last saved",
        ),
        sa.Column(
            "list_total", _MONEY, nullable=False, comment="First year at list prices"
        ),
        sa.Column(
            "annual_total", _MONEY, nullable=False, comment="Seats for a year (ARR)"
        ),
        sa.Column(
            "one_off_total", _MONEY, nullable=False, comment="Services, charged once"
        ),
        sa.Column("notes", sa.Text),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column(
            "answered_at",
            sa.DateTime(timezone=True),
            comment="When accepted or declined",
        ),
        sa.Column("synced_at", sa.DateTime(timezone=True)),
        sa.Column(
            "synced_quote_id",
            _UUID,
            comment="The Business Central quote made from this one",
        ),
        sa.Column("created_by", _UUID),
        sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("1")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=_NOW,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=_NOW,
        ),
        sa.UniqueConstraint("owner_profile_id", "id", name="uq_sales_quotes_owner_id"),
        sa.UniqueConstraint(
            "owner_profile_id", "quote_number", name="uq_sales_quotes_quote_number"
        ),
        sa.UniqueConstraint(
            "owner_profile_id", "synced_quote_id", name="uq_sales_quotes_synced_quote"
        ),
        sa.ForeignKeyConstraint(
            ["owner_profile_id", "deal_id"],
            ["deals.owner_profile_id", "deals.id"],
            name="fk_sales_quotes_deal",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_profile_id", "synced_quote_id"],
            ["quotes.owner_profile_id", "quotes.id"],
            name="fk_sales_quotes_synced_quote",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "length(currency) = 3 AND currency = upper(currency)",
            name=op.f("ck_sales_quotes_valid_currency"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'sent', 'accepted', 'declined', 'synced')",
            name=op.f("ck_sales_quotes_valid_status"),
        ),
        sa.CheckConstraint(
            "valid_until >= quote_date",
            name=op.f("ck_sales_quotes_valid_after_quote_date"),
        ),
        sa.CheckConstraint(
            "annual_discount_pct >= 0 AND annual_discount_pct < 100",
            name=op.f("ck_sales_quotes_valid_annual_discount"),
        ),
        sa.CheckConstraint(
            "(status = 'synced') = (synced_quote_id IS NOT NULL)",
            name=op.f("ck_sales_quotes_linked_when_synced"),
        ),
        sa.CheckConstraint(
            "list_total >= 0 AND annual_total >= 0 AND one_off_total >= 0",
            name=op.f("ck_sales_quotes_totals_not_negative"),
        ),
    )
    op.create_index("ix_sales_quotes_deal", "sales_quotes", ["deal_id"])
    op.create_index(
        "ix_sales_quotes_status_valid", "sales_quotes", ["status", "valid_until"]
    )
    _isolate("sales_quotes")

    op.create_table(
        "sales_quote_lines",
        *_id_and_organisation("sales_quote_lines"),
        sa.Column("sales_quote_id", _UUID, nullable=False),
        sa.Column("line_number", sa.Integer, nullable=False),
        sa.Column("product_id", _UUID, nullable=False),
        sa.Column("product_name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("billing", sa.String(20), nullable=False),
        sa.Column(
            "quantity",
            sa.Integer,
            nullable=False,
            comment="Seats, or units of a service",
        ),
        sa.Column("discount_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column(
            "list_price",
            _MONEY,
            nullable=False,
            comment="Per user per month, or per unit",
        ),
        sa.Column(
            "unit_price",
            _MONEY,
            nullable=False,
            comment="List price after the discounts",
        ),
        sa.Column("list_total", _MONEY, nullable=False),
        sa.Column(
            "line_total",
            _MONEY,
            nullable=False,
            comment="For a year, or once for a service",
        ),
        sa.UniqueConstraint(
            "sales_quote_id", "line_number", name="uq_sales_quote_lines_number"
        ),
        sa.ForeignKeyConstraint(
            ["owner_profile_id", "sales_quote_id"],
            ["sales_quotes.owner_profile_id", "sales_quotes.id"],
            name="fk_sales_quote_lines_quote",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_profile_id", "product_id"],
            ["products.owner_profile_id", "products.id"],
            name="fk_sales_quote_lines_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "kind IN ('seat', 'service')",
            name=op.f("ck_sales_quote_lines_valid_kind"),
        ),
        sa.CheckConstraint(
            "(kind = 'service' AND billing = 'once') OR "
            "(kind = 'seat' AND billing IN ('annual', 'monthly'))",
            name=op.f("ck_sales_quote_lines_billing_matches_kind"),
        ),
        sa.CheckConstraint(
            "quantity > 0", name=op.f("ck_sales_quote_lines_quantity_positive")
        ),
        sa.CheckConstraint(
            "discount_pct BETWEEN 0 AND 100",
            name=op.f("ck_sales_quote_lines_valid_discount"),
        ),
    )
    op.create_index("ix_sales_quote_lines_product", "sales_quote_lines", ["product_id"])
    _isolate("sales_quote_lines")


def _id_and_organisation(table: str) -> list[sa.Column | sa.Constraint]:
    return [
        sa.Column(
            "id", _UUID, nullable=False, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column(
            "owner_profile_id",
            _UUID,
            nullable=False,
            comment="Organisation this row belongs to",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.ForeignKeyConstraint(
            ["owner_profile_id"],
            ["owner_profiles.id"],
            name=op.f(f"fk_{table}_owner_profile_id_owner_profiles"),
        ),
    ]


def _isolate(table: str) -> None:
    op.create_index(op.f(f"ix_{table}_owner_profile_id"), table, ["owner_profile_id"])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY organisation_isolation ON {table} "
        f"USING ({_POLICY}) WITH CHECK ({_POLICY})"
    )


def downgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    lost = op.get_bind().execute(
        sa.text(
            "SELECT quote_number, status, currency, annual_total, one_off_total "
            "FROM sales_quotes ORDER BY quote_number"
        )
    )
    for quote in lost:
        log.warning(
            "Dropping Sales Desk quote %s (%s, %s %s a year and %s once)",
            quote.quote_number,
            quote.status,
            quote.currency,
            quote.annual_total,
            quote.one_off_total,
        )
    op.drop_table("sales_quote_lines")
    op.drop_table("sales_quotes")
    op.drop_constraint("uq_quotes_owner_id", "quotes", type_="unique")
