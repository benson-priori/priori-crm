"""Products: seats and services, categories, fixed prices per currency

Revision ID: e5a6b7c8d9f0
Revises: d4f5b6c7e8a9
Create Date: 2026-12-16 10:00:00.000000

Every product becomes a seat licence in the category Other, at the dollar price
it has. ``usd_per_seat_month`` is renamed ``usd_price``, since a service is not
priced by seat or month. ``product_prices`` holds prices set by hand in other
currencies; it starts empty, so every price is still converted as before.

The downgrade drops the fixed prices and the kind, and logs each product it
does that to.
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5a6b7c8d9f0"
down_revision: str | None = "d4f5b6c7e8a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

_POLICY = (
    "current_setting('app.rls_bypass', true) = 'on' OR owner_profile_id = "
    "NULLIF(current_setting('app.current_org', true), '')::uuid"
)


def upgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")

    op.alter_column(
        "products",
        "usd_per_seat_month",
        new_column_name="usd_price",
        existing_type=sa.Numeric(12, 2),
        existing_nullable=False,
        comment=(
            "List price in US dollars: per user per month (seat) or per unit "
            "(service); other currencies are converted from it unless they "
            "have a fixed price"
        ),
    )
    op.add_column(
        "products",
        sa.Column(
            "category",
            sa.String(60),
            nullable=False,
            server_default=sa.text("'Other'"),
            comment="Group on the price list, such as Microsoft 365 or Services",
        ),
    )
    op.add_column(
        "products",
        sa.Column(
            "kind",
            sa.String(10),
            nullable=False,
            server_default=sa.text("'seat'"),
            comment="seat (per user per month) | service (one-off per unit)",
        ),
    )
    op.create_check_constraint(
        op.f("ck_products_category_not_blank"), "products", "btrim(category) <> ''"
    )
    op.create_check_constraint(
        op.f("ck_products_valid_kind"), "products", "kind IN ('seat', 'service')"
    )

    op.create_table(
        "product_prices",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "owner_profile_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="Organisation this row belongs to",
        ),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "currency",
            sa.String(3),
            nullable=False,
            comment="Never USD: that price is products.usd_price",
        ),
        sa.Column(
            "price",
            sa.Numeric(12, 2),
            nullable=False,
            comment="List price per user per month (seat) or per unit (service)",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_prices")),
        sa.ForeignKeyConstraint(
            ["owner_profile_id"],
            ["owner_profiles.id"],
            name=op.f("fk_product_prices_owner_profile_id_owner_profiles"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_profile_id", "product_id"],
            ["products.owner_profile_id", "products.id"],
            name="fk_product_prices_product",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "product_id", "currency", name="uq_product_prices_product_currency"
        ),
        sa.CheckConstraint(
            "length(currency) = 3 AND currency = upper(currency)",
            name=op.f("ck_product_prices_valid_currency"),
        ),
        sa.CheckConstraint("currency <> 'USD'", name=op.f("ck_product_prices_not_usd")),
        sa.CheckConstraint("price > 0", name=op.f("ck_product_prices_positive_price")),
    )
    op.create_index(
        op.f("ix_product_prices_owner_profile_id"),
        "product_prices",
        ["owner_profile_id"],
    )
    op.execute("ALTER TABLE product_prices ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE product_prices FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY organisation_isolation ON product_prices "
        f"USING ({_POLICY}) WITH CHECK ({_POLICY})"
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("SET LOCAL app.rls_bypass = 'on'"))

    for price in bind.execute(
        sa.text(
            "SELECT p.owner_profile_id, p.name, f.currency, f.price "
            "FROM product_prices f JOIN products p ON p.id = f.product_id "
            "ORDER BY 1, 2, 3"
        )
    ):
        log.warning("Organisation %s: dropping the fixed price of %r, %s %s", *price)
    for service in bind.execute(
        sa.text(
            "SELECT owner_profile_id, name FROM products "
            "WHERE kind = 'service' ORDER BY 1, 2"
        )
    ):
        log.warning(
            "Organisation %s: the service %r becomes a product priced per seat "
            "per month; deactivate or correct it",
            *service,
        )

    op.drop_table("product_prices")
    op.drop_column("products", "kind")
    op.drop_column("products", "category")
    op.alter_column(
        "products",
        "usd_price",
        new_column_name="usd_per_seat_month",
        existing_type=sa.Numeric(12, 2),
        existing_nullable=False,
        comment=(
            "List price per seat per month in US dollars; other currencies "
            "are derived from it at quote time"
        ),
    )
