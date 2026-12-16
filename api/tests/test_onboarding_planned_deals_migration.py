"""Onboardings, planned deals and quotas, up and down, on their own database."""

import json

import pytest

from app.common.tenancy import row_security_sql
from tests.conftest import USING_POSTGRES
from tests.scratch_database import ORG, OTHER_ORG, copy_of, template_at
from tests.test_companies_migration import Desk

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(not USING_POSTGRES, reason="migrations need PostgreSQL"),
]

BEFORE, AFTER = "a7c8d9e0f1b2", "b8d9e0f1a2c3"


@pytest.fixture(scope="module")
def template():
    with template_at(BEFORE) as name:
        yield name


@pytest.fixture
def old(template):
    with copy_of(template, Desk) as database:
        yield database


def _company(old, name="Acme", **values):
    return old.add("companies", **{"name": name, "currency": "KES", **values})


def _deal(old, company, rep, number=1, **values):
    return old.add(
        "deals",
        **{
            "company_id": company,
            "owner_id": rep,
            "deal_number": f"DL-{number:04}",
            "name": "Premium",
            "value": "500.00",
            "currency": "KES",
            **values,
        },
    )


def _prospect(old, name, **values):
    return old.add(
        "nurture_prospects",
        **{"company_name": name, "engage_on": "2026-08-01", **values},
    )


def test_prospects_join_the_company_with_their_name(old):
    rep = old.person()
    acme = _company(old, "Acme", contact="Asha")
    _company(old, "New Co", owner_profile_id=OTHER_ORG)
    known = _prospect(
        old, " acme ", contact="Brian", note="Waits", est_annual_value="10.00"
    )
    first = _prospect(
        old, "New Co", contact="Carol", owner_id=rep, created_at="2026-01-01"
    )
    second = _prospect(old, "new co", contact="Dan", created_at="2026-02-01")

    old.move("upgrade", AFTER)
    rows = {
        str(row["id"]): row
        for row in old.run(
            "SELECT p.id, c.id::text AS company, c.name, c.contact, c.currency AS "
            "company_currency, c.owner_profile_id::text AS organisation, p.title, "
            "p.type, p.currency, p.est_value, p.why, p.deal_id "
            "FROM planned_deals p JOIN companies c ON c.id = p.company_id"
        )
    }
    assert rows[known]["company"] == acme
    assert rows[known]["why"] == "Waits\nContact: Brian"
    assert (rows[known]["currency"], str(rows[known]["est_value"])) == ("USD", "10.00")
    new = rows[first]
    assert (new["name"], new["contact"], new["company_currency"]) == (
        "New Co",
        "Carol",
        "USD",
    )
    assert (new["organisation"], new["why"], new["title"], new["type"]) == (
        ORG,
        None,
        "New opportunity",
        "nurture",
    )
    assert rows[second]["company"] == new["company"]
    assert rows[second]["why"] == "Contact: Dan"

    old.move("downgrade", BEFORE)
    back = old.one(
        "SELECT company_name, contact, note, est_annual_value "
        "FROM nurture_prospects WHERE id = CAST(:id AS uuid)",
        id=known,
    )
    assert (back["company_name"], back["contact"]) == ("Acme", "Asha")
    assert back["note"] == "Waits\nContact: Brian"
    old.move("upgrade", AFTER)


def test_parked_deals_get_a_planned_deal_and_down_lists_what_goes(old):
    rep, company = old.person(), _company(old)
    parked = _deal(
        old,
        company,
        rep,
        status="parked",
        parked_until="2026-09-01",
        resume_stage="negotiation",
        stage="negotiation",
    )
    old.add(
        "deal_activities",
        deal_id=parked,
        type="note",
        stage_label="Negotiation",
        note="Something",
        activity_date="2026-05-02",
    )
    moved = _deal(old, company, rep, 2)
    old.move("upgrade", AFTER)
    planned = old.one(
        "SELECT deal_id::text, type, title, currency, est_value::text AS value, why, "
        "engage_on::text AS day, moved_at FROM planned_deals"
    )
    assert planned == {
        "deal_id": parked,
        "type": "parked",
        "title": "Premium",
        "currency": "KES",
        "value": "500.00",
        "why": "Something",
        "day": "2026-09-01",
        "moved_at": None,
    }

    shared = {"company_id": company, "engage_on": "2026-10-01", "currency": "KES"}
    old.add(
        "planned_deals", **shared, title="Gone", deal_id=moved, moved_at="2026-06-01"
    )
    old.add(
        "planned_deals", **shared, title="Phones", est_value="70.00", next_step="Call"
    )
    said = old.move("downgrade", BEFORE)
    assert "Dropping the moved planned deal 'Gone' with Acme" in said
    assert "The estimate of 'Phones' with Acme was KES 70.00" in said
    left = old.one("SELECT company_name, note, est_annual_value FROM nurture_prospects")
    assert left == {
        "company_name": "Acme",
        "note": "Phones\nNext: Call\nEstimate: KES 70.00",
        "est_annual_value": None,
    }
    assert old.one("SELECT count(*) AS n FROM deals WHERE status = 'parked'")["n"] == 1
    old.move("upgrade", AFTER)


def test_onboardings_take_the_deals_owner(old):
    rep, company = old.person(), _company(old)
    ids = [
        old.add(
            "onboardings",
            company_id=company,
            deal_id=_deal(old, company, rep, number),
            plan_label=label,
            template_version=1,
            created_at="2026-03-01T22:30:00+00",
        )
        for number, label in enumerate(("Premium", "Premium, 20 seats"), start=1)
    ]
    old.move("upgrade", AFTER)
    rows = {
        str(row["id"]): row
        for row in old.run(
            "SELECT id, owner_id, start_on::text AS start, target_on, notes "
            "FROM onboardings"
        )
    }
    assert {row["owner_id"] for row in rows.values()} == {rep}
    assert {(row["start"], row["target_on"]) for row in rows.values()} == {
        ("2026-03-02", None)
    }
    assert [rows[i]["notes"] for i in ids] == [None, "Plan: Premium, 20 seats"]

    old.add(
        "onboardings",
        company_id=company,
        owner_id=rep,
        start_on="2026-07-01",
        template_version=2,
    )
    said = old.move("downgrade", BEFORE)
    assert "Dropping the onboarding of Acme started on 2026-07-01: it has no" in said
    assert "Dropping the onboarding notes of Acme: Plan: Premium, 20 seats" in said
    labels = {
        row["plan_label"] for row in old.run("SELECT plan_label FROM onboardings")
    }
    assert labels == {"Premium"}
    old.move("upgrade", AFTER)


def test_targets_become_yearly_quotas(old):
    rep = str(old.person())
    stored = {
        "annual_billing_discount_pct": "12",
        "default_rep_target": "30000.00",
        "rep_targets": {rep: "45000.50"},
    }
    old.run(
        "INSERT INTO organisation_settings (owner_profile_id, section, value, "
        "updated_at) VALUES (CAST(:id AS uuid), 'sales_desk', CAST(:value AS json), "
        "now())",
        id=ORG,
        value=json.dumps(stored),
    )
    old.move("upgrade", AFTER)
    read = "SELECT value FROM organisation_settings WHERE section = 'sales_desk'"
    value = old.one(read)["value"]
    assert value == {
        "annual_billing_discount_pct": "12",
        "default_rep_quota": {"USD": "120000.00"},
        "rep_quotas": {rep: {"USD": "180002.00"}},
    }
    value["rep_quotas"][rep]["KES"] = "900.00"
    old.run(
        "UPDATE organisation_settings SET value = CAST(:value AS json)",
        value=json.dumps(value),
    )
    assert f"dropping the KES quota of rep {rep}" in old.move("downgrade", BEFORE)
    assert old.one(read)["value"] == stored
    old.move("upgrade", AFTER)


def test_the_renamed_table_keeps_the_shared_row_security(old):
    old.move("upgrade", AFTER)
    read = (
        "SELECT c.relforcerowsecurity, p.polname, "
        "pg_get_expr(p.polqual, c.oid) AS reads, "
        "pg_get_expr(p.polwithcheck, c.oid) AS writes "
        "FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid "
        "WHERE c.relname = 'planned_deals'"
    )
    migrated = old.one(read)
    old.run(row_security_sql("planned_deals"))
    assert migrated == old.one(read)
