"""Companies and deals, up and down, on a database of its own."""

import pytest

from app.common.tenancy import row_security_sql
from tests.conftest import USING_POSTGRES
from tests.scratch_database import ORG, OTHER_ORG, Scratch, copy_of, template_at

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(not USING_POSTGRES, reason="migrations need PostgreSQL"),
]

BEFORE, AFTER = "e5a6b7c8d9f0", "f6b7c8d9e0a1"

LOST = {
    "status": "lost",
    "close_reason": "Price too high",
    "close_note": "Over budget",
    "closed_at": "2026-05-01",
}


class Desk(Scratch):
    """The database before companies, with shorthands for its records."""

    def person(self) -> str:
        return self.one(
            "INSERT INTO users (id, email, password_hash, first_name, last_name, "
            "role, is_active, created_at, updated_at) VALUES (gen_random_uuid(), "
            "'rep@example.com', 'x', 'Rep', 'One', 'member', true, now(), now()) "
            "RETURNING id"
        )["id"]

    def customer(self, name="Acme", **values) -> str:
        return self.add(
            "customers",
            **{
                "customer_type": "business",
                "company_name": name,
                "currency": "KES",
                **values,
            },
        )

    def deal(self, customer, rep, **values) -> str:
        return self.add(
            "deals",
            **{
                "customer_id": customer,
                "owner_id": rep,
                "product": "Microsoft 365 E3",
                "seats": 20,
                "value": "1000.00",
                "currency": "USD",
                **values,
            },
        )

    def line(self, deal, label, day) -> None:
        self.add(
            "deal_activities",
            deal_id=deal,
            stage_label=label,
            note="Something",
            activity_date=day,
        )


@pytest.fixture(scope="module")
def template():
    with template_at(BEFORE) as name:
        yield name


@pytest.fixture
def old(template):
    with copy_of(template, Desk) as database:
        yield database


def test_every_customer_gets_a_linked_company(old):
    rep = old.person()
    acme = old.customer(
        "Acme",
        customer_code="CUS-1",
        first_name="Asha",
        last_name="Otieno",
        email="asha@acme.example",
        phone="+254700000000",
        city="Nairobi",
        industry="Healthcare",
        tenant_domain="acme.example",
        primary_currency="USD",
        owner_id=rep,
    )
    person = old.customer(
        None, customer_type="individual", first_name="Wanjiru", last_name="K"
    )
    before = old.run("SELECT * FROM customers ORDER BY id")
    old.move("upgrade", AFTER)

    company = old.one("SELECT * FROM companies WHERE customer_id = :c", c=acme)
    assert {
        key: company[key]
        for key in (
            "name",
            "contact",
            "email",
            "phone",
            "city",
            "industry",
            "tenant_domain",
            "currency",
            "owner_id",
        )
    } == {
        "name": "Acme",
        "contact": "Asha Otieno",
        "email": "asha@acme.example",
        "phone": "+254700000000",
        "city": "Nairobi",
        "industry": "Healthcare",
        "tenant_domain": "acme.example",
        "currency": "USD",
        "owner_id": rep,
    }
    other = old.one("SELECT * FROM companies WHERE customer_id = :c", c=person)
    assert (other["name"], other["currency"]) == ("Wanjiru K", "KES")
    assert old.run("SELECT * FROM customers ORDER BY id") == before


def test_names_stay_unique_and_each_change_is_listed(old):
    old.customer("Acme", customer_code="CUS-1", created_at="2026-01-01")
    old.customer("ACME ", customer_code="CUS-2", created_at="2026-01-02")
    old.customer("Acme", owner_profile_id=OTHER_ORG)
    old.customer("  ", customer_code="CUS-3")
    said = old.move("upgrade", AFTER)

    names = old.run("SELECT owner_profile_id::text AS org, name FROM companies")
    assert {(row["org"], row["name"]) for row in names} == {
        (ORG, "Acme"),
        (ORG, "ACME (CUS-2)"),
        (ORG, "Customer CUS-3"),
        (OTHER_ORG, "Acme"),
    }
    assert "the company of customer CUS-2 ('ACME') is called 'ACME (CUS-2)'" in said


def test_a_deleted_customer_gets_a_company_only_when_it_has_deals(old):
    rep = old.person()
    gone = old.customer("Gone", status="deleted")
    kept = old.customer("Kept", status="deleted", customer_code="CUS-9")
    old.deal(kept, rep)
    said = old.move("upgrade", AFTER)
    rows = old.run("SELECT customer_id::text AS customer FROM companies")
    assert [row["customer"] for row in rows] == [kept]
    assert gone not in said
    assert "deleted customer CUS-9 still has deals" in said


def test_deals_are_numbered_named_and_moved_to_the_company(old):
    rep = old.person()
    customer = old.customer()
    second = old.deal(customer, rep, created_at="2026-03-01", seats=1)
    first = old.deal(customer, rep, created_at="2026-02-01", **LOST)
    other = old.deal(
        old.customer("Beta", owner_profile_id=OTHER_ORG),
        rep,
        owner_profile_id=OTHER_ORG,
    )
    onboarding = old.add(
        "onboardings",
        deal_id=first,
        customer_id=customer,
        plan_label="E3 · 20 seats",
        template_version=1,
    )
    old.move("upgrade", AFTER)

    deals = {
        str(row["id"]): row
        for row in old.run(
            "SELECT d.*, c.customer_id::text AS customer FROM deals d "
            "JOIN companies c ON c.id = d.company_id"
        )
    }
    assert [deals[i]["deal_number"] for i in (first, second, other)] == [
        "DL-0001",
        "DL-0002",
        "DL-0001",
    ]
    assert deals[first]["name"] == "Microsoft 365 E3 · 20 seats"
    assert deals[second]["name"] == "Microsoft 365 E3 · 1 seat"
    assert deals[first]["customer"] == customer
    assert deals[first]["close_reason"] == "Price too high"
    assert deals[first]["expected_close"] is None
    assert (
        old.one(
            "SELECT last_value FROM reference_sequences WHERE scope_key = :k",
            k=f"{ORG}:deal_number",
        )["last_value"]
        == 2
    )
    assert (
        old.one("SELECT company_id FROM onboardings WHERE id = :i", i=onboarding)[
            "company_id"
        ]
        == deals[first]["company_id"]
    )


def test_history_lines_get_a_type(old):
    deal = old.deal(old.customer(), old.person(), **LOST)
    for day, label in enumerate(
        (
            "Activation",
            "Activation",
            "Qualification",
            "Moved to future pipeline",
            "Qualification",
            "Closed — Lost",
        ),
        start=1,
    ):
        old.line(deal, label, f"2026-04-{day:02d}")
    old.move("upgrade", AFTER)
    rows = old.run("SELECT type FROM deal_activities ORDER BY activity_date")
    assert [row["type"] for row in rows] == [
        "note",
        "note",
        "stage",
        "stage",
        "stage",
        "lost",
    ]


def test_the_new_table_has_the_shared_row_security(old):
    old.move("upgrade", AFTER)
    read = (
        "SELECT c.relrowsecurity, c.relforcerowsecurity, p.polname, "
        "pg_get_expr(p.polqual, c.oid) AS reads, "
        "pg_get_expr(p.polwithcheck, c.oid) AS writes "
        "FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid "
        "WHERE c.relname = 'companies'"
    )
    migrated = old.one(read)
    old.run(row_security_sql("companies"))
    assert migrated == old.one(read)
    assert migrated["relforcerowsecurity"] is True


def test_down_lists_what_it_drops_and_up_works_again(old):
    rep = old.person()
    customer = old.customer("Acme", email="info@acme.example")
    old.deal(customer, rep)
    old.move("upgrade", AFTER)

    prospect = old.add(
        "companies", name="Prospect", currency="KES", email="INFO@acme.example"
    )
    old.add("companies", name="Nobody", currency="KES")
    won = old.add(
        "deals",
        company_id=prospect,
        owner_id=rep,
        deal_number="DL-0002",
        name="Security review",
        value="5.00",
        currency="KES",
        status="won",
        closed_at="2026-06-01",
        expected_close="2026-06-30",
    )
    old.add(
        "deal_activities",
        deal_id=won,
        type="won",
        stage_label="Won",
        note="Deal won",
        activity_date="2026-06-01",
    )

    said = old.move("downgrade", BEFORE)
    assert "dropping the company 'Nobody', which has no deals" in said
    assert "adding a customer for the company 'Prospect'" in said
    assert "deal DL-0002 ('Security review') loses its expected close" in said
    assert "closed deal DL-0002 had no reason or note" in said
    deals = old.run(
        "SELECT d.product, d.seats, c.company_name, c.email FROM deals d "
        "JOIN customers c ON c.id = d.customer_id ORDER BY 1"
    )
    assert [tuple(row.values()) for row in deals] == [
        ("Microsoft 365 E3", 20, "Acme", "info@acme.example"),
        ("Security review", 1, "Prospect", None),
    ]

    old.move("upgrade", AFTER)
    assert [
        row["name"] for row in old.run("SELECT name FROM companies ORDER BY name")
    ] == ["Acme", "Prospect"]
