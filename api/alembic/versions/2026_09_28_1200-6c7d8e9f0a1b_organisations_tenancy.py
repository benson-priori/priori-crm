"""Organisations: every business record belongs to one

Revision ID: 6c7d8e9f0a1b
Revises: 5a1b2c3d4e5f
Create Date: 2026-09-28 12:00:00.000000

ADR-0015. Until now there was one organisation (the owner profile with the
fixed id ``00000000-0000-0000-0000-000000000001``). This migration makes
organisations plural:

- owner_profiles: ``slug`` (addresses the organisation in links, unique),
  ``status`` (active | suspended) and a random-id server default. The
  existing profile gets a slug made from its name. When business data
  exists but the profile row was never created, it is created here (with
  memberships for the existing users) so every record has an organisation.
- ``owner_profile_id`` on the 22 business tables, filled with the first
  organisation, NOT NULL, indexed, with a foreign key; nullable on
  audit_events and email_outbox.
- Numbers, references, customer emails, vendor emails, billing-profile
  codes and snapshot hashes become unique per organisation.
- reference_sequences keys are prefixed with the organisation
  (``<org id>:<key>``) and the trigger that maintains them reads the row's
  organisation.
- PostgreSQL row-level security on the 22 tables: rows are visible only
  when ``owner_profile_id`` matches the ``app.current_org`` setting, or when
  ``app.rls_bypass`` is on (migrations, the scheduler, the platform console).

Downgrade is refused while more than one organisation exists: records of
different organisations could not be told apart afterwards.
"""

import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = "6c7d8e9f0a1b"
down_revision: Union[str, None] = "5a1b2c3d4e5f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FIRST_ORGANISATION_ID = "00000000-0000-0000-0000-000000000001"

TENANT_TABLES = (
    "customers",
    "customer_billing_profiles",
    "deals",
    "deal_activities",
    "nurture_prospects",
    "onboardings",
    "onboarding_tasks",
    "invoices",
    "invoice_line_items",
    "payments",
    "quotes",
    "quote_line_items",
    "vendors",
    "expenses",
    "expense_line_items",
    "expense_documents",
    "expense_payments",
    "purchase_orders",
    "purchase_order_line_items",
    "purchase_order_documents",
    "purchase_order_payments",
    "owner_profile_snapshots",
)
STAMPED_TABLES = ("audit_events", "email_outbox")

SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{0,38}[a-z0-9]$"

POLICY = "organisation_isolation"
POLICY_EXPRESSION = (
    "current_setting('app.rls_bypass', true) = 'on' "
    "OR owner_profile_id = NULLIF(current_setting('app.current_org', true), '')::uuid"
)

# Unique per organisation: (table, constraint, columns).
COMPOSITE_UNIQUES = (
    ("customer_billing_profiles", "uq_customer_billing_profiles_code", ["code"]),
    ("customers", "uq_customers_email", ["email"]),
    ("expenses", "uq_expenses_expense_number", ["expense_number"]),
    ("expenses", "uq_expenses_expense_reference", ["expense_reference"]),
    ("invoices", "uq_invoices_invoice_number", ["invoice_number"]),
    ("owner_profile_snapshots", "uq_owner_snapshots_content_hash", ["content_hash"]),
    ("purchase_orders", "uq_purchase_orders_po_number", ["po_number"]),
    ("purchase_orders", "uq_purchase_orders_po_reference", ["po_reference"]),
    ("quotes", "uq_quotes_quote_number", ["quote_number"]),
    ("quotes", "uq_quotes_quote_reference", ["quote_reference"]),
)
# invoice_reference was unique only through its index; it gains a constraint.
NEW_UNIQUES = (("invoices", "uq_invoices_invoice_reference", ["invoice_reference"]),)
# Column indexes that were unique and become plain lookups.
UNIQUE_TO_PLAIN_INDEXES = (
    ("expenses", "ix_expenses_expense_number", "expense_number"),
    ("expenses", "ix_expenses_expense_reference", "expense_reference"),
    ("invoices", "ix_invoices_invoice_number", "invoice_number"),
    ("invoices", "ix_invoices_invoice_reference", "invoice_reference"),
    ("purchase_orders", "ix_purchase_orders_po_number", "po_number"),
    ("purchase_orders", "ix_purchase_orders_po_reference", "po_reference"),
    ("quotes", "ix_quotes_quote_number", "quote_number"),
)

# The reference high-water-mark trigger function, before and after: scope
# keys gain the row's organisation.
_DATE_SCOPED_REGEX = r"^[A-Za-z0-9_]+-[0-9]{8}-[0-9]+$"
_GLOBAL_REGEX = r"^[A-Za-z0-9_]+-[0-9]+$"


def _trigger_function(organisation_aware: bool) -> str:
    org_declare = "    v_org         text;\n" if organisation_aware else ""
    org_read = (
        "    v_org := row_to_json(NEW) ->> 'owner_profile_id';\n"
        "    IF v_col_value IS NULL OR v_org IS NULL THEN\n"
        if organisation_aware
        else "    IF v_col_value IS NULL THEN\n"
    )
    org_prefix = "v_org || ':' || " if organisation_aware else ""
    return f"""
CREATE OR REPLACE FUNCTION bump_reference_sequence()
RETURNS trigger AS $$
DECLARE
    v_col_value   text;
{org_declare}    v_lock_key    text := TG_ARGV[0];
    v_date_scoped boolean := TG_ARGV[1]::boolean;
    v_scope_key   text;
    v_suffix      bigint;
BEGIN
    v_col_value := row_to_json(NEW) ->> TG_ARGV[2];
{org_read}        RETURN NEW;
    END IF;

    IF v_date_scoped THEN
        IF v_col_value !~ '{_DATE_SCOPED_REGEX}' THEN
            RETURN NEW;
        END IF;
        v_scope_key := {org_prefix}v_lock_key || '_'
                       || split_part(v_col_value, '-', 1)
                       || '-' || split_part(v_col_value, '-', 2);
        v_suffix := split_part(v_col_value, '-', 3)::bigint;
    ELSE
        IF v_col_value !~ '{_GLOBAL_REGEX}' THEN
            RETURN NEW;
        END IF;
        v_scope_key := {org_prefix}v_lock_key;
        v_suffix := split_part(v_col_value, '-', 2)::bigint;
    END IF;

    INSERT INTO reference_sequences (scope_key, last_value)
    VALUES (v_scope_key, v_suffix)
    ON CONFLICT (scope_key)
    DO UPDATE SET last_value = GREATEST(reference_sequences.last_value, EXCLUDED.last_value);

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


def _slugify(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40].strip("-")
    if len(base) < 2:
        base = "organisation"
    slug, n = base, 1
    while slug in taken:
        n += 1
        suffix = f"-{n}"
        slug = base[: 40 - len(suffix)].strip("-") + suffix
    taken.add(slug)
    return slug


def _has_business_data(bind) -> bool:
    for table in (*TENANT_TABLES, "reference_sequences"):
        if bind.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")).scalar():  # noqa: S608
            return True
    return bool(
        bind.execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM users "
                "WHERE role IN ('admin', 'manager', 'member'))"
            )
        ).scalar()
    )


def upgrade() -> None:
    bind = op.get_bind()
    # Row-level security may already bind this role on a re-run.
    bind.execute(sa.text("SET LOCAL app.rls_bypass = 'on'"))

    # Organisations: slug, status, random ids.
    op.add_column(
        "owner_profiles",
        sa.Column(
            "slug",
            sa.String(40),
            nullable=True,
            comment="Short name that addresses the organisation in links (?org=)",
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'active'"),
            comment="active | suspended (platform operator only)",
        ),
    )
    op.alter_column("owner_profiles", "id", server_default=sa.text("gen_random_uuid()"))

    first_exists = bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM owner_profiles WHERE id = CAST(:id AS uuid))"
        ),
        {"id": FIRST_ORGANISATION_ID},
    ).scalar()
    if not first_exists and _has_business_data(bind):
        from app.lib.config import settings

        bind.execute(
            sa.text(
                "INSERT INTO owner_profiles (id, full_name) VALUES (CAST(:id AS uuid), :name)"
            ),
            {"id": FIRST_ORGANISATION_ID, "name": settings.APP_NAME},
        )
        bind.execute(
            sa.text(
                """
                INSERT INTO organisation_memberships (owner_profile_id, user_id, role, status)
                SELECT CAST(:owner AS uuid), u.id, u.role,
                       CASE WHEN u.is_active THEN 'active' ELSE 'deactivated' END
                FROM users AS u
                WHERE u.role IN ('admin', 'manager', 'member')
                ON CONFLICT DO NOTHING
                """
            ),
            {"owner": FIRST_ORGANISATION_ID},
        )
        first_exists = True

    taken: set[str] = set()
    for row in bind.execute(
        sa.text("SELECT id, full_name FROM owner_profiles ORDER BY created_at, id")
    ).fetchall():
        bind.execute(
            sa.text("UPDATE owner_profiles SET slug = :slug WHERE id = :id"),
            {"slug": _slugify(row.full_name, taken), "id": row.id},
        )
    op.alter_column("owner_profiles", "slug", nullable=False)
    op.create_unique_constraint(
        op.f("uq_owner_profiles_slug"), "owner_profiles", ["slug"]
    )
    op.create_check_constraint(
        op.f("ck_owner_profiles_status"),
        "owner_profiles",
        "status IN ('active', 'suspended')",
    )
    op.create_check_constraint(
        op.f("ck_owner_profiles_slug_format"),
        "owner_profiles",
        f"slug ~ '{SLUG_PATTERN}'",
    )

    # The organisation of every business record. The constant default
    # fills existing rows without rewriting the table; it is dropped once
    # the column is in place, so new rows must name their organisation.
    for table in (*TENANT_TABLES, *STAMPED_TABLES):
        tenant = table in TENANT_TABLES
        op.add_column(
            table,
            sa.Column(
                "owner_profile_id",
                UUID(as_uuid=True),
                nullable=True,
                server_default=(
                    sa.text(f"'{FIRST_ORGANISATION_ID}'::uuid")
                    if first_exists
                    else None
                ),
                comment=(
                    "Organisation this row belongs to"
                    if tenant
                    else "Organisation the row belongs to (null = none in scope)"
                ),
            ),
        )
        op.alter_column(
            table, "owner_profile_id", server_default=None, nullable=not tenant
        )
        op.create_index(
            op.f(f"ix_{table}_owner_profile_id"), table, ["owner_profile_id"]
        )
        op.create_foreign_key(
            op.f(f"fk_{table}_owner_profile_id_owner_profiles"),
            table,
            "owner_profiles",
            ["owner_profile_id"],
            ["id"],
        )

    # Unique within an organisation.
    for table, name, columns in COMPOSITE_UNIQUES:
        op.drop_constraint(name, table, type_="unique")
        op.create_unique_constraint(op.f(name), table, ["owner_profile_id", *columns])
    for table, name, columns in NEW_UNIQUES:
        op.create_unique_constraint(op.f(name), table, ["owner_profile_id", *columns])
    for table, name, column in UNIQUE_TO_PLAIN_INDEXES:
        op.drop_index(name, table_name=table)
        op.create_index(op.f(name), table, [column])
    op.drop_index("uq_customers_email_lower", table_name="customers")
    op.create_index(
        op.f("uq_customers_email_lower"),
        "customers",
        ["owner_profile_id", sa.text("lower(email)")],
        unique=True,
    )
    op.drop_index("uq_vendors_email_not_null", table_name="vendors")
    op.create_index(
        op.f("uq_vendors_email_not_null"),
        "vendors",
        ["owner_profile_id", "email"],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )

    # Numbering per organisation.
    bind.execute(
        sa.text(
            "UPDATE reference_sequences SET scope_key = :org || ':' || scope_key "
            "WHERE scope_key !~ '^[0-9a-f-]{36}:'"
        ),
        {"org": FIRST_ORGANISATION_ID},
    )
    op.execute(_trigger_function(organisation_aware=True))

    # Row-level security.
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {table}")
        op.execute(
            f"CREATE POLICY {POLICY} ON {table} "
            f"USING ({POLICY_EXPRESSION}) WITH CHECK ({POLICY_EXPRESSION})"
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("SET LOCAL app.rls_bypass = 'on'"))
    others = bind.execute(
        sa.text("SELECT count(*) FROM owner_profiles WHERE id <> CAST(:id AS uuid)"),
        {"id": FIRST_ORGANISATION_ID},
    ).scalar()
    if others:
        raise RuntimeError(
            "Cannot downgrade: more than one organisation exists. Export and remove "
            "the other organisations first."
        )

    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.execute(_trigger_function(organisation_aware=False))
    bind.execute(
        sa.text(
            "UPDATE reference_sequences SET scope_key = substr(scope_key, 38) "
            "WHERE scope_key LIKE :prefix"
        ),
        {"prefix": f"{FIRST_ORGANISATION_ID}:%"},
    )

    op.drop_index(op.f("uq_vendors_email_not_null"), table_name="vendors")
    op.create_index(
        "uq_vendors_email_not_null",
        "vendors",
        ["email"],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )
    op.drop_index(op.f("uq_customers_email_lower"), table_name="customers")
    op.create_index(
        "uq_customers_email_lower", "customers", [sa.text("lower(email)")], unique=True
    )
    for table, name, column in UNIQUE_TO_PLAIN_INDEXES:
        op.drop_index(op.f(name), table_name=table)
        op.create_index(name, table, [column], unique=True)
    for table, name, _columns in NEW_UNIQUES:
        op.drop_constraint(op.f(name), table, type_="unique")
    for table, name, columns in COMPOSITE_UNIQUES:
        op.drop_constraint(op.f(name), table, type_="unique")
        op.create_unique_constraint(name, table, columns)

    for table in (*STAMPED_TABLES, *TENANT_TABLES):
        op.drop_constraint(
            op.f(f"fk_{table}_owner_profile_id_owner_profiles"),
            table,
            type_="foreignkey",
        )
        op.drop_index(op.f(f"ix_{table}_owner_profile_id"), table_name=table)
        op.drop_column(table, "owner_profile_id")

    op.drop_constraint(
        op.f("ck_owner_profiles_slug_format"), "owner_profiles", type_="check"
    )
    op.drop_constraint(
        op.f("ck_owner_profiles_status"), "owner_profiles", type_="check"
    )
    op.drop_constraint(op.f("uq_owner_profiles_slug"), "owner_profiles", type_="unique")
    op.alter_column("owner_profiles", "id", server_default=None)
    op.drop_column("owner_profiles", "status")
    op.drop_column("owner_profiles", "slug")
