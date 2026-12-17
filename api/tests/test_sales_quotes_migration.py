"""Sales Desk quote tables, up and down, on a database of their own."""

import pytest

from app.common.tenancy import row_security_sql
from tests.conftest import USING_POSTGRES
from tests.scratch_database import ORG, copy_of, template_at
from tests.test_companies_migration import Desk

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(not USING_POSTGRES, reason="migrations need PostgreSQL"),
]

BEFORE, AFTER = "f6b7c8d9e0a1", "a7c8d9e0f1b2"


@pytest.fixture(scope="module")
def template():
    with template_at(BEFORE) as name:
        yield name


@pytest.fixture
def old(template):
    with copy_of(template, Desk) as database:
        yield database


def test_both_tables_have_the_shared_row_security(old):
    old.move("upgrade", AFTER)
    read = (
        "SELECT c.relname, c.relforcerowsecurity, p.polname, "
        "pg_get_expr(p.polqual, c.oid) AS reads, "
        "pg_get_expr(p.polwithcheck, c.oid) AS writes "
        "FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid "
        "WHERE c.relname LIKE 'sales_quote%' ORDER BY 1"
    )
    migrated = old.run(read)
    assert [row["relname"] for row in migrated] == ["sales_quote_lines", "sales_quotes"]
    for table in ("sales_quotes", "sales_quote_lines"):
        old.run(row_security_sql(table))
    assert migrated == old.run(read)


def test_old_deal_quotes_stay_and_down_lists_what_it_drops(old):
    rep, customer = old.person(), old.customer("Acme")
    company = old.add("companies", name="Acme", currency="KES", customer_id=customer)
    deal = old.add(
        "deals",
        company_id=company,
        owner_id=rep,
        deal_number="DL-0001",
        name="Premium",
        value="5.00",
        currency="KES",
    )
    quote = old.add(
        "quotes",
        quote_number="QTE-20260501-001",
        quote_reference="QT-0001",
        customer_id=customer,
        deal_id=deal,
        transaction_date="2026-05-01",
        due_date="2026-05-31",
        currency="KES",
        total_due="116.00",
    )
    old.move("upgrade", AFTER)
    read = f"SELECT deal_id::text, status, total_due FROM quotes WHERE id = '{quote}'"  # noqa: S608
    kept = old.one(read)
    assert kept["deal_id"] == deal
    assert old.run("SELECT 1 FROM sales_quotes") == []

    old.add(
        "sales_quotes",
        owner_profile_id=ORG,
        quote_number="QTE-20260601-001",
        deal_id=deal,
        currency="KES",
        quote_date="2026-06-01",
        valid_until="2026-06-30",
        status="synced",
        synced_quote_id=quote,
        annual_discount_pct="15",
        list_total="1200.00",
        annual_total="1020.00",
        one_off_total="0",
    )
    said = old.move("downgrade", BEFORE)
    assert (
        "Dropping Sales Desk quote QTE-20260601-001 (synced, KES 1020.00 a year "
        "and 0.00 once)" in said
    )
    assert old.one(read) == kept
    old.move("upgrade", AFTER)
