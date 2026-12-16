"""Onboarding owners and dates, planned deals, yearly quotas

Revision ID: b8d9e0f1a2c3
Revises: a7c8d9e0f1b2
Create Date: 2026-12-16 18:00:00.000000

- onboardings: an owner (the deal's), a start (the day it was made), a go-live
  date (empty on the ones there are), notes and a version. A deal is optional
  and can have more than one. ``plan_label`` goes; where it says something else
  than the deal's name it moves to the notes.
- onboarding_tasks: waiting on the customer, and a note.
- nurture_prospects becomes planned_deals. Each belongs to a company: the one
  with its name, else a new one. Estimates were in dollars and stay so. Every
  parked deal gets a planned deal.
- Sales Desk settings: the quarterly dollar targets become yearly quotas per
  currency, four times as high.

What has no place on the other side is logged.
"""

import json
import logging
from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8d9e0f1a2c3"
down_revision: str | None = "a7c8d9e0f1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

_UUID = postgresql.UUID(as_uuid=True)
_QUARTERS = 4
_PROSPECT_TITLE = "New opportunity"

#: Constraints and indexes that keep their rule under the table's new name.
_RENAMED = (
    ("CONSTRAINT", "pk_{}"),
    ("CONSTRAINT", "fk_{}_owner_id_users"),
    ("CONSTRAINT", "fk_{}_owner_profile_id_owner_profiles"),
    ("INDEX", "ix_{}_engage_on"),
    ("INDEX", "ix_{}_owner_id"),
    ("INDEX", "ix_{}_owner_profile_id"),
)


def upgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    _upgrade_onboardings()
    _upgrade_planned_deals()
    _convert_targets(_to_quotas)


def downgrade() -> None:
    op.execute("SET LOCAL app.rls_bypass = 'on'")
    _convert_targets(_to_targets)
    _downgrade_planned_deals()
    _downgrade_onboardings()


# Onboardings


def _upgrade_onboardings() -> None:
    for column in (
        sa.Column("owner_id", _UUID, comment="Who delivers it"),
        sa.Column("start_on", sa.Date),
        sa.Column(
            "target_on",
            sa.Date,
            comment="Go-live date; null only on ones from before it was asked",
        ),
        sa.Column("notes", sa.Text),
        sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("1")),
    ):
        op.add_column("onboardings", column)
    op.execute(
        """
        UPDATE onboardings o
        SET owner_id = d.owner_id,
            start_on = (o.created_at AT TIME ZONE 'Africa/Nairobi')::date,
            notes = CASE WHEN o.plan_label <> d.name
                         THEN 'Plan: ' || o.plan_label END
        FROM deals d WHERE d.id = o.deal_id
        """
    )
    op.alter_column("onboardings", "owner_id", nullable=False)
    op.alter_column("onboardings", "start_on", nullable=False)
    op.alter_column(
        "onboardings",
        "deal_id",
        nullable=True,
        comment="The won deal it delivers, if any",
        existing_comment="Won deal this checklist was created from",
    )
    op.drop_column("onboardings", "plan_label")
    op.drop_constraint("uq_onboardings_deal_id", "onboardings", type_="unique")
    op.create_foreign_key(
        op.f("fk_onboardings_owner_id_users"),
        "onboardings",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(op.f("ix_onboardings_owner_id"), "onboardings", ["owner_id"])
    op.create_check_constraint(
        op.f("ck_onboardings_target_after_start"),
        "onboardings",
        "target_on >= start_on",
    )

    op.add_column(
        "onboarding_tasks",
        sa.Column(
            "waiting",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="Waiting on the customer",
        ),
    )
    op.add_column("onboarding_tasks", sa.Column("note", sa.Text))
    op.create_check_constraint(
        op.f("ck_onboarding_tasks_waiting_only_when_open"),
        "onboarding_tasks",
        "NOT (done AND waiting)",
    )


def _downgrade_onboardings() -> None:
    bind = op.get_bind()
    lost = bind.execute(
        sa.text(
            """
            DELETE FROM onboardings o USING companies c
            WHERE c.id = o.company_id AND (
                o.deal_id IS NULL OR EXISTS (
                    SELECT 1 FROM onboardings n
                    WHERE n.deal_id = o.deal_id
                      AND (n.created_at, n.id) > (o.created_at, o.id)
                )
            )
            RETURNING c.name, o.start_on, o.deal_id IS NULL AS without_deal
            """
        )
    )
    for row in lost:
        log.warning(
            "Dropping the onboarding of %s started on %s: %s",
            row.name,
            row.start_on,
            "it has no deal" if row.without_deal else "its deal has a later one",
        )
    written = bind.execute(
        sa.text(
            """
            SELECT c.name, o.notes, (
                SELECT string_agg(t.label || ': ' || t.note, '; ' ORDER BY t.position)
                FROM onboarding_tasks t
                WHERE t.onboarding_id = o.id AND t.note IS NOT NULL
            ) AS task_notes
            FROM onboardings o JOIN companies c ON c.id = o.company_id
            ORDER BY c.name
            """
        )
    )
    for row in written:
        if row.notes or row.task_notes:
            log.warning(
                "Dropping the onboarding notes of %s: %s",
                row.name,
                " | ".join(filter(None, (row.notes, row.task_notes))),
            )

    op.drop_constraint(
        op.f("ck_onboarding_tasks_waiting_only_when_open"),
        "onboarding_tasks",
        type_="check",
    )
    op.drop_column("onboarding_tasks", "note")
    op.drop_column("onboarding_tasks", "waiting")

    op.add_column(
        "onboardings",
        sa.Column(
            "plan_label",
            sa.String(300),
            comment="What is being delivered: the name of the deal when it was won",
        ),
    )
    op.execute(
        "UPDATE onboardings o SET plan_label = d.name FROM deals d "
        "WHERE d.id = o.deal_id"
    )
    op.alter_column("onboardings", "plan_label", nullable=False)
    op.alter_column(
        "onboardings",
        "deal_id",
        nullable=False,
        comment="Won deal this checklist was created from",
        existing_comment="The won deal it delivers, if any",
    )
    op.create_unique_constraint("uq_onboardings_deal_id", "onboardings", ["deal_id"])
    op.drop_constraint(
        op.f("ck_onboardings_target_after_start"), "onboardings", type_="check"
    )
    op.drop_index(op.f("ix_onboardings_owner_id"), table_name="onboardings")
    op.drop_constraint(
        op.f("fk_onboardings_owner_id_users"), "onboardings", type_="foreignkey"
    )
    for column in ("owner_id", "start_on", "target_on", "notes", "version"):
        op.drop_column("onboardings", column)


# Planned deals


def _rename(old: str, new: str) -> None:
    op.rename_table(old, new)
    for kind, name in _RENAMED:
        was, now = name.format(old), name.format(new)
        if kind == "INDEX":
            op.execute(f"ALTER INDEX {was} RENAME TO {now}")
        else:
            op.execute(f"ALTER TABLE {new} RENAME CONSTRAINT {was} TO {now}")


def _upgrade_planned_deals() -> None:
    _rename("nurture_prospects", "planned_deals")
    op.drop_constraint(
        op.f("ck_nurture_prospects_ck_nurture_prospects_company_not_empty"),
        "planned_deals",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_nurture_prospects_ck_nurture_prospects_est_value_non_05bd"),
        "planned_deals",
        type_="check",
    )
    op.alter_column(
        "planned_deals",
        "est_annual_value",
        new_column_name="est_value",
        comment="Estimated annual value",
        existing_comment="Estimated annual value (est. ARR) if we win the company",
    )
    op.alter_column(
        "planned_deals",
        "note",
        new_column_name="why",
        comment="Why we are waiting",
        existing_comment="Why/when to engage (rendered verbatim on the list)",
    )
    op.alter_column(
        "planned_deals",
        "owner_id",
        comment="Sales rep; null only on ones from before it was asked",
        existing_comment="Sales rep who owns this prospect (null = unassigned)",
    )
    op.alter_column(
        "planned_deals",
        "engage_on",
        comment="When to pick it up",
        existing_comment="Engage-by date driving the due badges and notifications",
    )
    op.alter_column(
        "planned_deals",
        "created_by",
        comment=None,
        existing_comment="User who created this prospect",
    )
    for column in (
        sa.Column("company_id", _UUID),
        sa.Column("title", sa.String(255), comment="What we would sell them"),
        sa.Column(
            "type", sa.String(10), nullable=False, server_default=sa.text("'nurture'")
        ),
        sa.Column(
            "currency",
            sa.String(3),
            comment="The company's, or the parked deal's",
        ),
        sa.Column("next_step", sa.String(500)),
        sa.Column(
            "deal_id", _UUID, comment="The deal it became, or the parked deal it holds"
        ),
        sa.Column(
            "moved_at",
            sa.DateTime(timezone=True),
            comment="When it moved to the pipeline",
        ),
        sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("1")),
    ):
        op.add_column("planned_deals", column)

    _give_prospects_a_company()
    op.drop_column("planned_deals", "company_name")
    op.drop_column("planned_deals", "contact")
    _add_parked_deals()

    for column in ("company_id", "title", "currency"):
        op.alter_column("planned_deals", column, nullable=False)
    op.create_unique_constraint(
        "uq_planned_deals_deal", "planned_deals", ["owner_profile_id", "deal_id"]
    )
    op.create_foreign_key(
        "fk_planned_deals_company",
        "planned_deals",
        "companies",
        ["owner_profile_id", "company_id"],
        ["owner_profile_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_planned_deals_deal",
        "planned_deals",
        "deals",
        ["owner_profile_id", "deal_id"],
        ["owner_profile_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_planned_deals_company", "planned_deals", ["company_id"])
    for name, rule in (
        ("valid_currency", "length(currency) = 3 AND currency = upper(currency)"),
        ("valid_type", "type IN ('nurture', 'parked')"),
        ("title_not_blank", "btrim(title) <> ''"),
        ("est_value_not_negative", "est_value >= 0"),
        ("deal_once_moved", "moved_at IS NULL OR deal_id IS NOT NULL"),
    ):
        op.create_check_constraint(
            op.f(f"ck_planned_deals_{name}"), "planned_deals", rule
        )


def _give_prospects_a_company() -> None:
    bind = op.get_bind()
    # The oldest prospect with a name no company has makes the company.
    made = bind.execute(
        sa.text(
            """
            INSERT INTO companies (owner_profile_id, name, contact, currency, owner_id)
            SELECT DISTINCT ON (p.owner_profile_id, lower(btrim(p.company_name)))
                   p.owner_profile_id, btrim(p.company_name), p.contact, 'USD',
                   p.owner_id
            FROM planned_deals p
            WHERE NOT EXISTS (
                SELECT 1 FROM companies c
                WHERE c.owner_profile_id = p.owner_profile_id
                  AND lower(c.name) = lower(btrim(p.company_name))
            )
            ORDER BY p.owner_profile_id, lower(btrim(p.company_name)), p.created_at,
                     p.id
            RETURNING owner_profile_id, name
            """
        )
    )
    for company in made:
        log.info(
            "Organisation %s: new company %r for a planned prospect",
            company.owner_profile_id,
            company.name,
        )
    op.execute(
        f"""
        UPDATE planned_deals p
        SET company_id = c.id,
            title = '{_PROSPECT_TITLE}',
            currency = 'USD',
            -- A contact the company does not have is kept in the reason.
            why = CASE
                WHEN nullif(btrim(p.contact), '') IS NULL
                     OR lower(btrim(p.contact)) = lower(btrim(coalesce(c.contact, '')))
                THEN p.why
                ELSE concat_ws(E'\\n', p.why, 'Contact: ' || btrim(p.contact))
            END
        FROM companies c
        WHERE c.owner_profile_id = p.owner_profile_id
          AND lower(c.name) = lower(btrim(p.company_name))
        """  # noqa: S608 - our own constant
    )


def _add_parked_deals() -> None:
    op.execute(
        """
        INSERT INTO planned_deals (
            owner_profile_id, company_id, title, type, owner_id, engage_on,
            est_value, currency, why, deal_id
        )
        SELECT d.owner_profile_id, d.company_id, d.name, 'parked', d.owner_id,
               d.parked_until, d.value, d.currency, (
                   SELECT a.note FROM deal_activities a WHERE a.deal_id = d.id
                   ORDER BY a.activity_date DESC, a.created_at DESC LIMIT 1
               ), d.id
        FROM deals d WHERE d.status = 'parked'
        """
    )


def _downgrade_planned_deals() -> None:
    bind = op.get_bind()
    # The old list had neither: a parked deal waits on its own, and a moved
    # prospect was removed.
    op.execute(
        "DELETE FROM planned_deals WHERE deal_id IS NOT NULL AND moved_at IS NULL"
    )
    gone = bind.execute(
        sa.text(
            """
            DELETE FROM planned_deals p USING companies c
            WHERE c.id = p.company_id AND p.moved_at IS NOT NULL
            RETURNING c.name, p.title
            """
        )
    )
    for row in gone:
        log.warning("Dropping the moved planned deal %r with %s", row.title, row.name)
    foreign = bind.execute(
        sa.text(
            """
            SELECT c.name, p.title, p.currency, p.est_value
            FROM planned_deals p JOIN companies c ON c.id = p.company_id
            WHERE p.currency <> 'USD' AND p.est_value IS NOT NULL
            ORDER BY c.name, p.title
            """
        )
    )
    for row in foreign:
        log.warning(
            "The estimate of %r with %s was %s %s; estimates were in dollars, so it "
            "moves to the note",
            row.title,
            row.name,
            row.currency,
            row.est_value,
        )

    op.add_column(
        "planned_deals",
        sa.Column(
            "company_name",
            sa.String(255),
            comment="Company we plan to engage (not yet a customer)",
        ),
    )
    op.add_column(
        "planned_deals",
        sa.Column("contact", sa.String(255), comment="Contact person at the company"),
    )
    op.execute(
        f"""
        UPDATE planned_deals p
        SET company_name = c.name,
            contact = c.contact,
            why = nullif(concat_ws(
                E'\\n',
                CASE WHEN p.title <> '{_PROSPECT_TITLE}' THEN p.title END,
                p.why,
                'Next: ' || p.next_step,
                CASE WHEN p.currency <> 'USD'
                     THEN 'Estimate: ' || p.currency || ' ' || p.est_value END
            ), ''),
            est_value = CASE WHEN p.currency = 'USD' THEN p.est_value END
        FROM companies c WHERE c.id = p.company_id
        """  # noqa: S608 - our own constant
    )
    op.alter_column("planned_deals", "company_name", nullable=False)

    for name in (
        "valid_currency",
        "valid_type",
        "title_not_blank",
        "est_value_not_negative",
        "deal_once_moved",
    ):
        op.drop_constraint(
            op.f(f"ck_planned_deals_{name}"), "planned_deals", type_="check"
        )
    op.drop_index("ix_planned_deals_company", table_name="planned_deals")
    op.drop_constraint("fk_planned_deals_deal", "planned_deals", type_="foreignkey")
    op.drop_constraint("fk_planned_deals_company", "planned_deals", type_="foreignkey")
    op.drop_constraint("uq_planned_deals_deal", "planned_deals", type_="unique")
    for column in (
        "company_id",
        "title",
        "type",
        "currency",
        "next_step",
        "deal_id",
        "moved_at",
        "version",
    ):
        op.drop_column("planned_deals", column)
    op.alter_column(
        "planned_deals",
        "why",
        new_column_name="note",
        comment="Why/when to engage (rendered verbatim on the list)",
        existing_comment="Why we are waiting",
    )
    op.alter_column(
        "planned_deals",
        "est_value",
        new_column_name="est_annual_value",
        comment="Estimated annual value (est. ARR) if we win the company",
        existing_comment="Estimated annual value",
    )
    _rename("planned_deals", "nurture_prospects")
    op.create_check_constraint(
        op.f("ck_nurture_prospects_ck_nurture_prospects_company_not_empty"),
        "nurture_prospects",
        "length(trim(company_name)) > 0",
    )
    op.create_check_constraint(
        op.f("ck_nurture_prospects_ck_nurture_prospects_est_value_non_05bd"),
        "nurture_prospects",
        "est_annual_value IS NULL OR est_annual_value >= 0",
    )


# Targets and quotas


def _convert_targets(convert) -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT owner_profile_id, value FROM organisation_settings "
            "WHERE section = 'sales_desk'"
        )
    ).all()
    for row in rows:
        after = convert(dict(row.value), row.owner_profile_id)
        if after != row.value:
            bind.execute(
                sa.text(
                    "UPDATE organisation_settings SET value = CAST(:value AS json) "
                    "WHERE owner_profile_id = :id AND section = 'sales_desk'"
                ),
                {"value": json.dumps(after), "id": row.owner_profile_id},
            )


def _to_quotas(value: dict, _organisation) -> dict:
    def yearly(target) -> dict[str, str]:
        return {"USD": str(Decimal(str(target)) * _QUARTERS)}

    if "default_rep_target" in value:
        value["default_rep_quota"] = yearly(value.pop("default_rep_target"))
    if "rep_targets" in value:
        value["rep_quotas"] = {
            rep: yearly(target) for rep, target in value.pop("rep_targets").items()
        }
    return value


def _to_targets(value: dict, organisation) -> dict:
    def quarterly(quotas: dict, whose: str) -> str | None:
        for currency, quota in quotas.items():
            if currency != "USD":
                log.warning(
                    "Organisation %s: dropping the %s quota of %s, %s a year",
                    organisation,
                    currency,
                    whose,
                    quota,
                )
        if "USD" not in quotas:
            return None
        return str(round(Decimal(str(quotas["USD"])) / _QUARTERS, 2))

    if "default_rep_quota" in value:
        value["default_rep_target"] = (
            quarterly(value.pop("default_rep_quota"), "reps without their own")
            or "0.00"
        )
    if "rep_quotas" in value:
        value["rep_targets"] = {
            rep: target
            for rep, quotas in value.pop("rep_quotas").items()
            if (target := quarterly(quotas, f"rep {rep}")) is not None
        }
    return value
