"""Settings sections absorb the Sales Desk and document columns; profile pictures

Revision ID: 7d8e9f0a1b2c
Revises: 6c7d8e9f0a1b
Create Date: 2026-09-28 13:00:00.000000

Seven owner_profiles columns move into organisation settings sections,
which are stored as JSON overrides (snake_case keys, decimals as strings):

- Documents: ``default_terms_and_conditions`` becomes the invoice, quote
  and purchase order terms (the editors applied it to all three),
  ``default_send_message`` the email text of each, and ``jurisdiction``
  stays ``jurisdiction``.
- Sales Desk: ``deal_stage_probabilities`` -> ``stage_probabilities``,
  ``rep_quarterly_targets`` -> ``rep_targets``,
  ``onboarding_task_template`` -> ``onboarding_tasks`` and
  ``onboarding_template_version`` -> ``onboarding_template_version``.

The annual discount stays in the Sales Desk section. The product catalogue
is not an organisation setting; a catalogue stored there earlier is left as
it is and ignored (unknown keys never resolve).

users gains ``avatar_storage_key`` for profile pictures.

Downgrade restores the columns from the sections.
"""

import json
from decimal import Decimal
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7d8e9f0a1b2c"
down_revision: Union[str, None] = "6c7d8e9f0a1b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Built-in stage probabilities when the organisation stored only some.
_DEFAULT_STAGE_PROBABILITIES = {
    "activation": "0.10",
    "qualification": "0.25",
    "proposal_quote": "0.50",
    "negotiation": "0.75",
}
_DOCUMENT_KEYS = (
    "invoice_terms",
    "quote_terms",
    "purchase_order_terms",
    "invoice_message",
    "quote_message",
    "purchase_order_message",
    "jurisdiction",
)
_SALES_DESK_KEYS = (
    "stage_probabilities",
    "rep_targets",
    "onboarding_tasks",
    "onboarding_template_version",
)

_settings = sa.table(
    "organisation_settings",
    sa.column("owner_profile_id"),
    sa.column("section"),
    sa.column("value", sa.JSON),
    sa.column("updated_at"),
)


def _load(value):
    if value is None:
        return None
    return json.loads(value) if isinstance(value, str) else value


def _sections(bind, organisation) -> dict[str, dict]:
    rows = bind.execute(
        sa.select(_settings.c.section, _settings.c.value).where(
            _settings.c.owner_profile_id == organisation
        )
    ).fetchall()
    return {row.section: dict(_load(row.value) or {}) for row in rows}


def _save(bind, organisation, section: str, value: dict, existed: bool) -> None:
    if existed and value:
        bind.execute(
            _settings.update()
            .where(
                _settings.c.owner_profile_id == organisation,
                _settings.c.section == section,
            )
            .values(value=value, updated_at=sa.func.now())
        )
    elif existed:
        bind.execute(
            _settings.delete().where(
                _settings.c.owner_profile_id == organisation,
                _settings.c.section == section,
            )
        )
    elif value:
        bind.execute(
            _settings.insert().values(
                owner_profile_id=organisation, section=section, value=value
            )
        )


def _decimal(value) -> str:
    return str(Decimal(str(value)))


def upgrade() -> None:
    bind = op.get_bind()
    op.add_column(
        "users", sa.Column("avatar_storage_key", sa.String(512), nullable=True)
    )

    profiles = bind.execute(
        sa.text(
            "SELECT id, default_terms_and_conditions, default_send_message, "
            "jurisdiction, deal_stage_probabilities, rep_quarterly_targets, "
            "onboarding_task_template, onboarding_template_version FROM owner_profiles"
        )
    ).fetchall()
    for profile in profiles:
        stored = _sections(bind, profile.id)
        existing = set(stored)
        documents = stored.get("documents", {})
        sales_desk = stored.get("sales_desk", {})

        terms = (profile.default_terms_and_conditions or "").strip()
        if terms:
            for key in ("invoice_terms", "quote_terms", "purchase_order_terms"):
                documents[key] = terms
        message = (profile.default_send_message or "").strip()
        if message:
            for key in ("invoice_message", "quote_message", "purchase_order_message"):
                documents[key] = message
        if profile.jurisdiction and profile.jurisdiction.upper() != "KE":
            documents["jurisdiction"] = profile.jurisdiction.upper()

        probabilities = _load(profile.deal_stage_probabilities)
        if probabilities:
            merged = dict(_DEFAULT_STAGE_PROBABILITIES)
            for stage, value in probabilities.items():
                if stage in merged:
                    try:
                        merged[stage] = _decimal(value)
                    except ArithmeticError:
                        continue
            sales_desk["stage_probabilities"] = dict(sorted(merged.items()))
        targets = _load(profile.rep_quarterly_targets)
        if targets:
            cleaned = {}
            for rep, value in targets.items():
                try:
                    cleaned[str(rep)] = str(
                        Decimal(str(value)).quantize(Decimal("0.01"))
                    )
                except ArithmeticError:
                    continue
            if cleaned:
                sales_desk["rep_targets"] = cleaned
        tasks = _load(profile.onboarding_task_template)
        if tasks:
            sales_desk["onboarding_tasks"] = [str(task) for task in tasks]
        if (profile.onboarding_template_version or 1) != 1:
            sales_desk["onboarding_template_version"] = (
                profile.onboarding_template_version
            )

        _save(bind, profile.id, "documents", documents, "documents" in existing)
        _save(bind, profile.id, "sales_desk", sales_desk, "sales_desk" in existing)

    bind.execute(
        sa.text("UPDATE owner_profiles SET settings_version = settings_version + 1")
    )
    for column in (
        "default_terms_and_conditions",
        "default_send_message",
        "jurisdiction",
        "onboarding_task_template",
        "onboarding_template_version",
        "deal_stage_probabilities",
        "rep_quarterly_targets",
    ):
        op.drop_column("owner_profiles", column)


def downgrade() -> None:
    bind = op.get_bind()
    op.add_column(
        "owner_profiles",
        sa.Column(
            "default_terms_and_conditions",
            sa.Text(),
            nullable=True,
            comment=(
                "Org default Terms & Conditions pre-filled on new POs "
                "(<= 2000 chars, enforced in the schema layer)"
            ),
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column(
            "default_send_message",
            sa.Text(),
            nullable=True,
            comment="Org default Send-email body pre-filled in the PO Send modal",
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column(
            "jurisdiction",
            sa.String(2),
            nullable=True,
            comment="Org jurisdiction (ISO 3166-1 alpha-2), e.g. 'KE'",
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column(
            "onboarding_task_template",
            sa.JSON(),
            nullable=True,
            comment=(
                "Org onboarding checklist template (ordered task labels); "
                "NULL = built-in 7-task default"
            ),
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column(
            "onboarding_template_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
            comment="Monotonic version of the onboarding task template",
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column(
            "deal_stage_probabilities",
            sa.JSON(),
            nullable=True,
            comment=(
                "Per-stage win probabilities for the weighted pipeline "
                "(stage value -> decimal string 0..1); NULL = built-in "
                "0.10/0.25/0.50/0.75 defaults"
            ),
        ),
    )
    op.add_column(
        "owner_profiles",
        sa.Column(
            "rep_quarterly_targets",
            sa.JSON(),
            nullable=True,
            comment=(
                "Per-rep quarterly won-value targets in USD (user id -> decimal "
                "string); reps without an entry fall back to the built-in default"
            ),
        ),
    )

    for (organisation,) in bind.execute(
        sa.text("SELECT id FROM owner_profiles")
    ).fetchall():
        stored = _sections(bind, organisation)
        existing = set(stored)
        documents = stored.get("documents", {})
        sales_desk = stored.get("sales_desk", {})

        bind.execute(
            sa.text(
                "UPDATE owner_profiles SET default_terms_and_conditions = :terms, "
                "default_send_message = :message, jurisdiction = :jurisdiction, "
                "onboarding_task_template = CAST(:tasks AS json), "
                "onboarding_template_version = :version, "
                "deal_stage_probabilities = CAST(:probabilities AS json), "
                "rep_quarterly_targets = CAST(:targets AS json) WHERE id = :id"
            ),
            {
                "id": organisation,
                "terms": documents.get("purchase_order_terms"),
                "message": documents.get("purchase_order_message"),
                "jurisdiction": documents.get("jurisdiction"),
                "tasks": json.dumps(sales_desk["onboarding_tasks"])
                if "onboarding_tasks" in sales_desk
                else None,
                "version": sales_desk.get("onboarding_template_version", 1),
                "probabilities": json.dumps(sales_desk["stage_probabilities"])
                if "stage_probabilities" in sales_desk
                else None,
                "targets": json.dumps(sales_desk["rep_targets"])
                if "rep_targets" in sales_desk
                else None,
            },
        )
        for key in _DOCUMENT_KEYS:
            documents.pop(key, None)
        for key in _SALES_DESK_KEYS:
            sales_desk.pop(key, None)
        _save(bind, organisation, "documents", documents, "documents" in existing)
        _save(bind, organisation, "sales_desk", sales_desk, "sales_desk" in existing)

    op.drop_column("users", "avatar_storage_key")
