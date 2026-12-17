"""Sales Desk companies, and deals that belong to one

Revision ID: f6b7c8d9e0a1
Revises: e5a6b7c8d9f0
Create Date: 2026-12-16 16:00:00.000000

Every customer gets a Sales Desk company linked to it, with the same name,
contact details, currency and sales rep. Customers themselves do not change. A
deleted customer gets one only when it has deals or onboardings, which need it.
Company names are unique, so a second customer with the same name gets its
customer code added to the company's name; each of those is logged.

Deals and onboardings move from the customer to its company. A deal gets a
number (DL-0001, oldest first) and its product and seats become its name.
Its history lines get a type. Deals have no expected close date until someone
sets one.

The downgrade moves them back to the customer. It adds a customer for each
company in use that has none, and logs that and everything it has to drop.
"""

import logging
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f6b7c8d9e0a1"
down_revision: str | None = "e5a6b7c8d9f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

_UUID = postgresql.UUID(as_uuid=True)
_NOW = sa.text("CURRENT_TIMESTAMP")

_POLICY = (
    "current_setting('app.rls_bypass', true) = 'on' OR owner_profile_id = "
    "NULLIF(current_setting('app.current_org', true), '')::uuid"
)


def upgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    _create_companies()
    _copy_customers()
    _upgrade_deals()
    _upgrade_activities()
    _upgrade_onboardings()


def _create_companies() -> None:
    # Lets companies reference (organisation, customer).
    op.create_unique_constraint(
        "uq_customers_owner_id", "customers", ["owner_profile_id", "id"]
    )
    op.create_table(
        "companies",
        sa.Column(
            "id", _UUID, nullable=False, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column(
            "owner_profile_id",
            _UUID,
            nullable=False,
            comment="Organisation this row belongs to",
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("industry", sa.String(100)),
        sa.Column("contact", sa.String(255), comment="Main contact person"),
        sa.Column("email", sa.String(255)),
        sa.Column("phone", sa.String(20)),
        sa.Column("city", sa.String(100)),
        sa.Column(
            "tenant_domain", sa.String(255), comment="Microsoft 365 tenant domain"
        ),
        sa.Column(
            "currency",
            sa.String(3),
            nullable=False,
            comment="Currency its deals start in; locked once it has a deal",
        ),
        sa.Column("owner_id", _UUID, comment="Sales rep who looks after the company"),
        sa.Column(
            "customer_id", _UUID, comment="Business Central customer, once it is one"
        ),
        sa.Column("created_by", _UUID, comment="User who added the company"),
        sa.Column(
            "version",
            sa.Integer,
            nullable=False,
            server_default=sa.text("1"),
            comment="Optimistic-locking version counter",
        ),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_companies")),
        sa.ForeignKeyConstraint(
            ["owner_profile_id"],
            ["owner_profiles.id"],
            name=op.f("fk_companies_owner_profile_id_owner_profiles"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_companies_owner_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_profile_id", "customer_id"],
            ["customers.owner_profile_id", "customers.id"],
            name="fk_companies_customer",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("owner_profile_id", "id", name="uq_companies_owner_id"),
        sa.UniqueConstraint(
            "owner_profile_id", "customer_id", name="uq_companies_customer"
        ),
        sa.CheckConstraint(
            "length(currency) = 3 AND currency = upper(currency)",
            name=op.f("ck_companies_valid_currency"),
        ),
        sa.CheckConstraint(
            "btrim(name) <> ''", name=op.f("ck_companies_name_not_blank")
        ),
    )
    op.create_index(
        "uq_companies_owner_name",
        "companies",
        ["owner_profile_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(op.f("ix_companies_owner_id"), "companies", ["owner_id"])
    op.create_index(
        op.f("ix_companies_owner_profile_id"), "companies", ["owner_profile_id"]
    )
    op.execute("ALTER TABLE companies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE companies FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY organisation_isolation ON companies "
        f"USING ({_POLICY}) WITH CHECK ({_POLICY})"
    )


def _copy_customers() -> None:
    bind = op.get_bind()
    customers = bind.execute(
        sa.text(
            """
            SELECT c.id, c.owner_profile_id, c.customer_code, c.status, c.email,
                   btrim(coalesce(
                       nullif(btrim(c.company_name), ''),
                       concat_ws(' ', c.first_name, c.last_name)
                   )) AS name
            FROM customers c
            WHERE c.status <> 'deleted'
               OR EXISTS (SELECT 1 FROM deals d WHERE d.customer_id = c.id)
               OR EXISTS (SELECT 1 FROM onboardings o WHERE o.customer_id = c.id)
            ORDER BY c.owner_profile_id, c.status = 'deleted', c.created_at, c.id
            """
        )
    ).all()
    taken: set[tuple[uuid.UUID, str]] = set()
    for customer in customers:
        organisation = customer.owner_profile_id
        code = customer.customer_code or str(customer.id)[:8]
        wanted = customer.name or customer.email or f"Customer {code}"
        name = wanted
        for suffix in (code, customer.id):
            if (organisation, name.lower()) not in taken:
                break
            ending = f" ({suffix})"
            name = wanted[: 255 - len(ending)] + ending
        taken.add((organisation, name.lower()))
        if name != customer.name:
            log.warning(
                "Organisation %s: the company of customer %s (%r) is called %r, "
                "because company names are unique and not blank",
                organisation,
                code,
                customer.name,
                name,
            )
        if customer.status == "deleted":
            log.warning(
                "Organisation %s: deleted customer %s still has deals or "
                "onboardings, so it gets the company %r",
                organisation,
                code,
                name,
            )
        bind.execute(
            sa.text(
                """
                INSERT INTO companies (
                    owner_profile_id, name, industry, contact, email, phone, city,
                    tenant_domain, currency, owner_id, customer_id, created_at,
                    updated_at
                )
                SELECT owner_profile_id, :name, industry,
                       nullif(btrim(concat_ws(' ', first_name, last_name)), ''),
                       email, phone, city, tenant_domain,
                       coalesce(primary_currency, currency), owner_id, id,
                       created_at, updated_at
                FROM customers WHERE id = :id
                """
            ),
            {"id": customer.id, "name": name},
        )


def _upgrade_deals() -> None:
    op.add_column("deals", sa.Column("company_id", _UUID))
    op.add_column(
        "deals",
        sa.Column(
            "deal_number",
            sa.String(20),
            comment="Number within the organisation (DL-0001)",
        ),
    )
    op.add_column(
        "deals",
        sa.Column("name", sa.String(255), comment="What is being sold, in a few words"),
    )
    op.add_column("deals", sa.Column("description", sa.Text))
    op.add_column(
        "deals",
        sa.Column(
            "expected_close",
            sa.Date,
            comment=(
                "When it should close; null only on deals from before this was asked"
            ),
        ),
    )
    op.add_column(
        "deals",
        sa.Column(
            "probability",
            sa.Integer,
            comment=(
                "Chance of winning in percent, when set by hand; null = the stage's"
            ),
        ),
    )
    op.add_column(
        "deals",
        sa.Column(
            "follow_up_on",
            sa.Date,
            comment="Date of the next contact, if one is planned",
        ),
    )
    op.add_column(
        "deals",
        sa.Column("follow_up_type", sa.String(10), comment="call | email | meeting"),
    )
    op.add_column("deals", sa.Column("follow_up_note", sa.String(500)))

    op.execute(
        """
        UPDATE deals d SET
            company_id = c.id,
            deal_number = 'DL-' || lpad(n.position::text,
                                        greatest(4, length(n.position::text)), '0'),
            name = left(btrim(d.product), 230) || ' · ' || d.seats
                   || CASE WHEN d.seats = 1 THEN ' seat' ELSE ' seats' END
        FROM companies c,
             (SELECT id, row_number() OVER (
                  PARTITION BY owner_profile_id ORDER BY created_at, id
              ) AS position FROM deals) n
        WHERE c.customer_id = d.customer_id AND n.id = d.id
        """
    )
    op.execute(
        """
        INSERT INTO reference_sequences (scope_key, last_value)
        SELECT owner_profile_id || '\\:deal_number', count(*) FROM deals
        GROUP BY owner_profile_id
        ON CONFLICT (scope_key) DO UPDATE SET last_value = excluded.last_value
        """
    )
    for column, kind in (
        ("company_id", _UUID),
        ("deal_number", sa.String(20)),
        ("name", sa.String(255)),
    ):
        op.alter_column("deals", column, existing_type=kind, nullable=False)

    op.drop_index("ix_deals_customer_status", table_name="deals")
    op.drop_index("ix_deals_customer_id", table_name="deals")
    op.drop_constraint("fk_deals_customer_id_customers", "deals", type_="foreignkey")
    for old in ("seats_positive", "closed_fields_present", "closed_fields_absent"):
        op.drop_constraint(op.f(f"ck_deals_ck_deals_{old}"), "deals", type_="check")
    for column in ("customer_id", "product", "seats"):
        op.drop_column("deals", column)

    op.create_unique_constraint(
        "uq_deals_owner_id", "deals", ["owner_profile_id", "id"]
    )
    op.create_unique_constraint(
        "uq_deals_deal_number", "deals", ["owner_profile_id", "deal_number"]
    )
    op.create_foreign_key(
        "fk_deals_company",
        "deals",
        "companies",
        ["owner_profile_id", "company_id"],
        ["owner_profile_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_deals_company_status", "deals", ["company_id", "status"])
    for name, rule in (
        ("name_not_blank", "btrim(name) <> ''"),
        ("valid_probability", "probability BETWEEN 0 AND 100"),
        (
            "valid_follow_up",
            "(follow_up_on IS NULL AND follow_up_type IS NULL "
            "AND follow_up_note IS NULL) OR "
            "(follow_up_on IS NOT NULL AND follow_up_type IS NOT NULL "
            "AND follow_up_type IN ('call', 'email', 'meeting'))",
        ),
        (
            "closed_at_when_closed",
            "(status IN ('won', 'lost')) = (closed_at IS NOT NULL)",
        ),
        ("lost_reason_present", "status <> 'lost' OR close_reason IS NOT NULL"),
        (
            "close_details_only_when_closed",
            "status IN ('won', 'lost') OR "
            "(close_reason IS NULL AND close_note IS NULL)",
        ),
    ):
        op.create_check_constraint(op.f(f"ck_deals_{name}"), "deals", rule)


def _upgrade_activities() -> None:
    op.add_column(
        "deal_activities",
        sa.Column(
            "type",
            sa.String(10),
            comment="call | email | meeting | note | stage | quote | won | lost",
        ),
    )
    # Older lines only say which stage the deal was at: a line where that
    # changed was a move, and the rest are notes.
    op.execute(
        """
        UPDATE deal_activities a SET type = CASE
            WHEN a.stage_label = 'Closed — Won' THEN 'won'
            WHEN a.stage_label = 'Closed — Lost' THEN 'lost'
            WHEN p.previous IS NOT NULL AND p.previous <> a.stage_label THEN 'stage'
            ELSE 'note' END
        FROM (SELECT id, lag(stage_label) OVER (
                  PARTITION BY deal_id ORDER BY activity_date, created_at, id
              ) AS previous FROM deal_activities) p
        WHERE p.id = a.id
        """
    )
    op.alter_column(
        "deal_activities", "type", existing_type=sa.String(10), nullable=False
    )
    op.create_check_constraint(
        op.f("ck_deal_activities_valid_type"),
        "deal_activities",
        "type IN ('call', 'email', 'meeting', 'note', 'stage', 'quote', 'won', 'lost')",
    )


def _upgrade_onboardings() -> None:
    op.add_column(
        "onboardings",
        sa.Column("company_id", _UUID, comment="Company being onboarded"),
    )
    op.execute(
        "UPDATE onboardings o SET company_id = c.id FROM companies c "
        "WHERE c.customer_id = o.customer_id"
    )
    op.alter_column("onboardings", "company_id", existing_type=_UUID, nullable=False)
    op.drop_index("ix_onboardings_customer_created", table_name="onboardings")
    op.drop_index("ix_onboardings_customer_id", table_name="onboardings")
    op.drop_constraint(
        "fk_onboardings_customer_id_customers", "onboardings", type_="foreignkey"
    )
    op.drop_column("onboardings", "customer_id")
    op.create_foreign_key(
        "fk_onboardings_company",
        "onboardings",
        "companies",
        ["owner_profile_id", "company_id"],
        ["owner_profile_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_onboardings_company_created", "onboardings", ["company_id", "created_at"]
    )


def downgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    _report_losses()
    _customers_for_companies()
    _downgrade_onboardings()
    op.drop_column("deal_activities", "type")
    _downgrade_deals()
    op.drop_table("companies")
    op.drop_constraint("uq_customers_owner_id", "customers", type_="unique")


def _report_losses() -> None:
    bind = op.get_bind()
    for row in bind.execute(
        sa.text(
            "SELECT owner_profile_id, name FROM companies c WHERE customer_id IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM deals d WHERE d.company_id = c.id) "
            "AND NOT EXISTS (SELECT 1 FROM onboardings o WHERE o.company_id = c.id) "
            "ORDER BY 1, 2"
        )
    ):
        log.warning(
            "Organisation %s: dropping the company %r, which has no deals", *row
        )
    for row in bind.execute(
        sa.text(
            "SELECT owner_profile_id, deal_number, name, expected_close, "
            "probability, follow_up_on, description FROM deals "
            "WHERE description IS NOT NULL OR expected_close IS NOT NULL "
            "OR probability IS NOT NULL OR follow_up_on IS NOT NULL ORDER BY 1, 2"
        )
    ):
        log.warning(
            "Organisation %s: deal %s (%r) loses its expected close (%s), "
            "probability (%s), follow-up (%s) and description (%r)",
            *row,
        )


def _customers_for_companies() -> None:
    bind = op.get_bind()
    for company in bind.execute(
        sa.text(
            "SELECT id, owner_profile_id, name FROM companies c "
            "WHERE customer_id IS NULL AND ("
            "EXISTS (SELECT 1 FROM deals d WHERE d.company_id = c.id) OR "
            "EXISTS (SELECT 1 FROM onboardings o WHERE o.company_id = c.id)) "
            "ORDER BY owner_profile_id, name"
        )
    ).all():
        log.warning(
            "Organisation %s: adding a customer for the company %r, whose deals "
            "need one; it has no customer code",
            company.owner_profile_id,
            company.name,
        )
        customer_id = uuid.uuid4()
        bind.execute(
            sa.text(
                """
                INSERT INTO customers (
                    id, owner_profile_id, customer_type, company_name, email, phone,
                    city, tenant_domain, currency, primary_currency, owner_id,
                    created_at
                )
                SELECT :customer, owner_profile_id, 'business', name,
                       CASE WHEN NOT EXISTS (
                           SELECT 1 FROM customers x
                           WHERE x.owner_profile_id = c.owner_profile_id
                             AND lower(x.email) = lower(c.email)
                       ) THEN email END,
                       phone, city, tenant_domain, currency, currency, owner_id,
                       created_at
                FROM companies c WHERE id = :company
                """
            ),
            {"customer": customer_id, "company": company.id},
        )
        bind.execute(
            sa.text("UPDATE companies SET customer_id = :customer WHERE id = :company"),
            {"customer": customer_id, "company": company.id},
        )


def _downgrade_onboardings() -> None:
    op.add_column("onboardings", sa.Column("customer_id", _UUID))
    op.execute(
        "UPDATE onboardings o SET customer_id = c.customer_id FROM companies c "
        "WHERE c.id = o.company_id"
    )
    op.drop_index("ix_onboardings_company_created", table_name="onboardings")
    op.drop_constraint("fk_onboardings_company", "onboardings", type_="foreignkey")
    op.drop_column("onboardings", "company_id")
    op.alter_column("onboardings", "customer_id", existing_type=_UUID, nullable=False)
    op.create_foreign_key(
        "fk_onboardings_customer_id_customers",
        "onboardings",
        "customers",
        ["customer_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_onboardings_customer_id", "onboardings", ["customer_id"])
    op.create_index(
        "ix_onboardings_customer_created", "onboardings", ["customer_id", "created_at"]
    )


def _downgrade_deals() -> None:
    bind = op.get_bind()
    op.add_column("deals", sa.Column("customer_id", _UUID))
    op.add_column("deals", sa.Column("product", sa.String(255)))
    op.add_column("deals", sa.Column("seats", sa.Integer))
    op.execute(
        "UPDATE deals d SET customer_id = c.customer_id FROM companies c "
        "WHERE c.id = d.company_id"
    )
    op.execute(
        r"""
        UPDATE deals SET
            product = coalesce(substring(name FROM '^(.+) · \d{1,9} seats?$'), name),
            seats = greatest(1, coalesce(
                substring(name FROM ' · (\d{1,9}) seats?$')::integer, 1))
        """
    )
    for name in (
        "name_not_blank",
        "valid_probability",
        "valid_follow_up",
        "closed_at_when_closed",
        "lost_reason_present",
        "close_details_only_when_closed",
    ):
        op.drop_constraint(op.f(f"ck_deals_{name}"), "deals", type_="check")
    # A closed deal used to need a reason and a note.
    for row in bind.execute(
        sa.text(
            """
            UPDATE deals SET
                close_reason = coalesce(close_reason, 'Relationship / trust'),
                close_note = coalesce(close_note, 'No note')
            WHERE status IN ('won', 'lost')
              AND (close_reason IS NULL OR close_note IS NULL)
            RETURNING owner_profile_id, deal_number, close_reason, close_note
            """
        )
    ):
        log.warning(
            "Organisation %s: closed deal %s had no reason or note; it now says "
            "%r and %r",
            *row,
        )
    op.execute("DELETE FROM reference_sequences WHERE scope_key LIKE '%\\:deal_number'")

    op.drop_index("ix_deals_company_status", table_name="deals")
    op.drop_constraint("fk_deals_company", "deals", type_="foreignkey")
    op.drop_constraint("uq_deals_deal_number", "deals", type_="unique")
    op.drop_constraint("uq_deals_owner_id", "deals", type_="unique")
    for column in (
        "company_id",
        "deal_number",
        "name",
        "description",
        "expected_close",
        "probability",
        "follow_up_on",
        "follow_up_type",
        "follow_up_note",
    ):
        op.drop_column("deals", column)
    for column, kind in (
        ("customer_id", _UUID),
        ("product", sa.String(255)),
        ("seats", sa.Integer),
    ):
        op.alter_column("deals", column, existing_type=kind, nullable=False)
    op.create_foreign_key(
        "fk_deals_customer_id_customers",
        "deals",
        "customers",
        ["customer_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_deals_customer_id", "deals", ["customer_id"])
    op.create_index("ix_deals_customer_status", "deals", ["customer_id", "status"])
    for name, rule in (
        ("seats_positive", "seats > 0"),
        (
            "closed_fields_present",
            "status NOT IN ('won', 'lost') OR (close_reason IS NOT NULL "
            "AND close_note IS NOT NULL AND closed_at IS NOT NULL)",
        ),
        (
            "closed_fields_absent",
            "status IN ('won', 'lost') OR (close_reason IS NULL "
            "AND close_note IS NULL AND closed_at IS NULL)",
        ),
    ):
        op.create_check_constraint(op.f(f"ck_deals_ck_deals_{name}"), "deals", rule)
