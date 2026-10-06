"""Create the products module: the catalogue becomes a table

Revision ID: 8e9f0a1b2c3d
Revises: 7d8e9f0a1b2c
Create Date: 2026-10-01 10:00:00.000000

Until now the price catalogue was the constant ``DEFAULT_PRODUCT_CATALOG``
(the eight Microsoft 365 SKUs of the design export), once briefly an
organisation setting. It becomes an organisation's own data:

- ``products``: one row per product (name, description, USD list price per
  seat per month, status, 1-based position, version), unique by name within
  an organisation whatever the status, with row-level security like every
  tenant table.
- ``quote_line_items.product_id`` and ``invoice_line_items.product_id``:
  the product a line was priced from (NULL = free-text line). The foreign
  key is composite, ``(owner_profile_id, product_id)`` ->
  ``products(owner_profile_id, id)``, so a line cannot point at another
  organisation's product, and ON DELETE RESTRICT, so a product some line
  uses cannot be deleted. Lines keep their own name and price.

Data: every organisation gets a catalogue. The source is, in order, a
catalogue stored in its ``products`` or ``sales_desk`` settings section
(key ``catalogue``, entries ``{name, usd_per_seat_month}``), else the eight
design SKUs, which this file carries its own copy of. Entries with a blank
name, a duplicate name (ignoring case and spaces) or a price that does not
parse, is not above zero or does not fit ``numeric(12, 2)`` are skipped;
list order becomes ``position``. Deal-desk quote lines whose item name
equals a product name get that product linked (best effort; invoices and
free-text lines stay unlinked).

Seeding and the settings cleanup are both safe to re-run: an organisation
that already owns products is left alone, so a second pass can never hand
it the design SKUs after the stored catalogue it was seeded from has gone.
The cleanup drops the ``catalogue`` key from the ``products`` and
``sales_desk`` sections, moves a stored
``products.annual_billing_discount_pct`` into ``sales_desk`` when that
section has none of its own, and deletes sections left empty. Only the
organisations whose resolved settings changed (the discount moved) get
``settings_version`` bumped.

Organisations created after this migration start with an empty catalogue.

The new foreign keys are added plainly, not ``NOT VALID`` + ``VALIDATE`` and
the indexes not ``CONCURRENTLY``: ``product_id`` is a brand-new column, all
NULL when the constraint is created (the backfill runs afterwards), so
validation scans nothing that can fail and is cheap, and the migration
runs in one transaction either way.

Downgrade drops the line item links and the table. Catalogue edits are lost
by design: the previous revision prices the seed constant.
"""

import json
import logging
from decimal import Decimal, InvalidOperation
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

log = logging.getLogger("alembic.runtime.migration")

# revision identifiers, used by Alembic.
revision: str = "8e9f0a1b2c3d"
down_revision: Union[str, None] = "7d8e9f0a1b2c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

POLICY = "organisation_isolation"
POLICY_EXPRESSION = (
    "current_setting('app.rls_bypass', true) = 'on' "
    "OR owner_profile_id = NULLIF(current_setting('app.current_org', true), '')::uuid"
)

# Longest name / most products, as in the model.
_NAME_MAX = 120
_MAX_PRODUCTS = 100
# Largest price numeric(12, 2) holds.
_PRICE_MAX = Decimal("9999999999.99")
_CENTS = Decimal("0.01")

# The eight design SKUs (a copy: a migration never imports the app).
_DESIGN_CATALOGUE = (
    ("Microsoft 365 Business Basic", "6.00"),
    ("Microsoft 365 Business Standard", "12.50"),
    ("Microsoft 365 Business Premium", "22.00"),
    ("Microsoft 365 E3", "36.00"),
    ("Microsoft 365 E5", "57.00"),
    ("Exchange Online Plan 1", "4.00"),
    ("Teams Phone Standard", "8.00"),
    ("Copilot for Microsoft 365", "30.00"),
)

_settings = sa.table(
    "organisation_settings",
    sa.column("owner_profile_id"),
    sa.column("section"),
    sa.column("value", sa.JSON),
    sa.column("updated_at"),
)

_products = sa.table(
    "products",
    sa.column("owner_profile_id", postgresql.UUID(as_uuid=True)),
    sa.column("name", sa.String),
    sa.column("usd_per_seat_month", sa.Numeric(12, 2)),
    sa.column("status", sa.String),
    sa.column("position", sa.Integer),
    sa.column("version", sa.Integer),
)


def _load(value):
    if value is None:
        return None
    return json.loads(value) if isinstance(value, str) else value


def _price(raw) -> Decimal | None:
    """A catalogue price as money, or None when it cannot be one."""
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        amount = Decimal(str(raw)).quantize(_CENTS)
    except (ArithmeticError, InvalidOperation, ValueError, TypeError):
        return None
    if not amount.is_finite() or amount <= 0 or amount > _PRICE_MAX:
        return None
    return amount


def _usable_entries(catalogue, organisation=None) -> list[tuple[str, Decimal]]:
    """The (name, price) pairs of a stored catalogue worth keeping, in order.

    Every entry that is skipped is logged with the organisation and the reason.
    """
    if not isinstance(catalogue, list):
        return []

    def skip(name, reason: str) -> None:
        log.warning(
            "products migration: organisation %s: skipped catalogue entry %r: %s",
            organisation,
            name,
            reason,
        )

    seen: set[str] = set()
    entries: list[tuple[str, Decimal]] = []
    for entry in catalogue:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            skip(entry, "not an object with a text name")
            continue
        name = entry["name"].strip()[:_NAME_MAX].strip()
        key = name.lower()
        if not name:
            skip(entry["name"], "blank name")
            continue
        if key in seen:
            skip(name, "duplicate name")
            continue
        price = _price(entry.get("usd_per_seat_month", entry.get("usdPerSeatMonth")))
        if price is None:
            skip(name, "price is missing, not a number, not above zero or too large")
            continue
        seen.add(key)
        entries.append((name, price))
    for name, _ in entries[_MAX_PRODUCTS:]:
        skip(name, f"over the {_MAX_PRODUCTS} product limit")
    return entries[:_MAX_PRODUCTS]


def _sections(bind) -> dict:
    """Every stored section of the two that ever held catalogue data."""
    rows = bind.execute(
        sa.select(
            _settings.c.owner_profile_id, _settings.c.section, _settings.c.value
        ).where(_settings.c.section.in_(("products", "sales_desk")))
    ).fetchall()
    stored: dict = {}
    for row in rows:
        value = _load(row.value)
        stored.setdefault(row.owner_profile_id, {})[row.section] = (
            dict(value) if isinstance(value, dict) else {}
        )
    return stored


def _write_section(bind, organisation, section: str, value: dict) -> None:
    where = (
        _settings.c.owner_profile_id == organisation,
        _settings.c.section == section,
    )
    if value:
        bind.execute(
            _settings.update()
            .where(*where)
            .values(value=value, updated_at=sa.func.now())
        )
    else:
        bind.execute(_settings.delete().where(*where))


def _seed_and_clean(bind) -> None:
    stored = _sections(bind)
    organisations = [
        row[0] for row in bind.execute(sa.text("SELECT id FROM owner_profiles"))
    ]
    # An organisation that already owns products is never seeded again: its
    # catalogue is its own data from here on, and the stored one this reads
    # was dropped by the first run. Without this, a re-run would hand the
    # design SKUs to every organisation whose catalogue it had consumed.
    already_seeded = {
        row[0]
        for row in bind.execute(
            sa.text("SELECT DISTINCT owner_profile_id FROM products")
        )
    }
    discount_moved: list = []

    for organisation in organisations:
        sections = stored.get(organisation, {})

        if organisation not in already_seeded:
            entries: list[tuple[str, Decimal]] = []
            for section in ("products", "sales_desk"):
                entries = _usable_entries(
                    sections.get(section, {}).get("catalogue"), organisation
                )
                if entries:
                    break
            if not entries:
                entries = [(name, Decimal(price)) for name, price in _DESIGN_CATALOGUE]

            rows = [
                {
                    "owner_profile_id": organisation,
                    "name": name,
                    "usd_per_seat_month": price,
                    "status": "active",
                    "position": position,
                    "version": 1,
                }
                for position, (name, price) in enumerate(entries, start=1)
            ]
            bind.execute(postgresql.insert(_products).on_conflict_do_nothing(), rows)

        # Settings cleanup: write a section only when its value changed.
        products = sections.get("products")
        sales_desk = sections.get("sales_desk")
        products_before = dict(products) if products is not None else None
        sales_desk_before = dict(sales_desk) if sales_desk is not None else None
        if products is not None:
            products.pop("catalogue", None)
            discount = products.pop("annual_billing_discount_pct", None)
            if discount is not None and (
                sales_desk is None or "annual_billing_discount_pct" not in sales_desk
            ):
                if sales_desk is None:
                    sales_desk = {}
                sales_desk["annual_billing_discount_pct"] = discount
                discount_moved.append(organisation)
        if sales_desk is not None:
            sales_desk.pop("catalogue", None)
        # sales_desk first: it may be a new row receiving the moved discount.
        if sales_desk is not None and sales_desk != sales_desk_before:
            if sales_desk_before is None:
                bind.execute(
                    _settings.insert().values(
                        owner_profile_id=organisation,
                        section="sales_desk",
                        value=sales_desk,
                    )
                )
            else:
                _write_section(bind, organisation, "sales_desk", sales_desk)
        if products is not None and products != products_before:
            _write_section(bind, organisation, "products", products)

    if discount_moved:
        bind.execute(
            sa.text(
                "UPDATE owner_profiles SET settings_version = settings_version + 1 "
                "WHERE id IN :ids"
            ).bindparams(sa.bindparam("ids", expanding=True)),
            {"ids": discount_moved},
        )


def _add_product_link(table: str, singular: str) -> None:
    op.add_column(
        table,
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="Catalogue product the line was priced from (NULL = free-text line)",
        ),
    )
    op.create_foreign_key(
        f"fk_{singular}_line_items_product",
        table,
        "products",
        ["owner_profile_id", "product_id"],
        ["owner_profile_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        f"ix_{singular}_line_items_product_id",
        table,
        ["product_id"],
        postgresql_where=sa.text("product_id IS NOT NULL"),
    )


def upgrade() -> None:
    bind = op.get_bind()
    # Row-level security may already bind this role on a re-run.
    bind.execute(sa.text("SET LOCAL app.rls_bypass = 'on'"))

    op.create_table(
        "products",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
            comment="System-generated product UUID",
        ),
        sa.Column(
            "owner_profile_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="Organisation this row belongs to",
        ),
        sa.Column(
            "name",
            sa.String(_NAME_MAX),
            nullable=False,
            comment="Product name; unique per organisation, ignoring case and spaces",
        ),
        sa.Column(
            "description",
            sa.Text(),
            nullable=True,
            comment="Optional description (at most 500 characters, schema-enforced)",
        ),
        sa.Column(
            "usd_per_seat_month",
            sa.Numeric(12, 2),
            nullable=False,
            comment=(
                "List price per seat per month in US dollars; other currencies "
                "are derived from it at quote time"
            ),
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'active'"),
            comment="active | inactive",
        ),
        sa.Column(
            "position",
            sa.Integer(),
            nullable=False,
            comment="Catalogue order, 1-based (the quote builder lists in this order)",
        ),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
            comment="Incremented on every write; used for optimistic concurrency",
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="UUID of the user who created this product",
        ),
        sa.Column(
            "updated_by",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="UUID of the user who last changed this product",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
        sa.ForeignKeyConstraint(
            ["owner_profile_id"],
            ["owner_profiles.id"],
            name=op.f("fk_products_owner_profile_id_owner_profiles"),
        ),
        sa.CheckConstraint(
            "btrim(name) <> ''", name=op.f("ck_products_name_not_blank")
        ),
        sa.CheckConstraint(
            "usd_per_seat_month > 0", name=op.f("ck_products_positive_price")
        ),
        sa.CheckConstraint(
            "status IN ('active', 'inactive')", name=op.f("ck_products_valid_status")
        ),
        sa.CheckConstraint("position > 0", name=op.f("ck_products_positive_position")),
        sa.UniqueConstraint("owner_profile_id", "id", name="uq_products_owner_id"),
    )
    op.create_index("ix_products_owner_profile_id", "products", ["owner_profile_id"])
    op.create_index(
        "uq_products_owner_name",
        "products",
        ["owner_profile_id", sa.text("lower(btrim(name))")],
        unique=True,
    )
    op.create_index(
        "ix_products_owner_status_position",
        "products",
        ["owner_profile_id", "status", "position"],
    )

    op.execute("ALTER TABLE products ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE products FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS {POLICY} ON products")
    op.execute(
        f"CREATE POLICY {POLICY} ON products "
        f"USING ({POLICY_EXPRESSION}) WITH CHECK ({POLICY_EXPRESSION})"
    )

    _add_product_link("quote_line_items", "quote")
    _add_product_link("invoice_line_items", "invoice")

    _seed_and_clean(bind)

    # Best effort: a deal-desk line is named after the product it was priced
    # from. Names are unique per organisation, so a match is unambiguous.
    op.execute(
        """
        UPDATE quote_line_items AS line
        SET product_id = product.id
        FROM quotes AS quote, products AS product
        WHERE quote.id = line.quote_id
          AND quote.deal_id IS NOT NULL
          AND product.owner_profile_id = line.owner_profile_id
          AND lower(btrim(product.name)) = lower(btrim(line.item_name))
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("SET LOCAL app.rls_bypass = 'on'"))

    for table, singular in (
        ("invoice_line_items", "invoice"),
        ("quote_line_items", "quote"),
    ):
        op.execute(
            f"ALTER TABLE {table} "
            f"DROP CONSTRAINT IF EXISTS fk_{singular}_line_items_product"
        )
        op.execute(f"DROP INDEX IF EXISTS ix_{singular}_line_items_product_id")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS product_id")

    # The policy and the indexes go with the table.
    op.execute("DROP TABLE IF EXISTS products")
