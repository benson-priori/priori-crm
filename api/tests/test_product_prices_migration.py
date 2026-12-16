"""Product kinds and fixed prices, up and down, on a database of its own."""

import pytest

from app.common.tenancy import row_security_sql
from tests.conftest import USING_POSTGRES
from tests.scratch_database import ORG, OTHER_ORG, copy_of, template_at

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(not USING_POSTGRES, reason="migrations need PostgreSQL"),
]

BEFORE, AFTER = "d4f5b6c7e8a9", "e5a6b7c8d9f0"


@pytest.fixture(scope="module")
def template():
    with template_at(BEFORE) as name:
        yield name


@pytest.fixture
def old(template):
    with copy_of(template) as database:
        yield database


def test_products_keep_their_price_and_become_seats(old):
    for org, name in ((ORG, "Premium"), (OTHER_ORG, "Basic")):
        old.add(
            "products",
            owner_profile_id=org,
            name=name,
            usd_per_seat_month="22.00",
            position=1,
        )
    old.move("upgrade", AFTER)

    rows = old.run("SELECT name, usd_price, kind, category FROM products ORDER BY name")
    assert [
        (r["name"], str(r["usd_price"]), r["kind"], r["category"]) for r in rows
    ] == [
        ("Basic", "22.00", "seat", "Other"),
        ("Premium", "22.00", "seat", "Other"),
    ]
    assert old.run("SELECT * FROM product_prices") == []


def test_the_new_table_has_the_shared_row_security(old):
    old.move("upgrade", AFTER)
    read = (
        "SELECT c.relrowsecurity, c.relforcerowsecurity, p.polname, "
        "pg_get_expr(p.polqual, c.oid) AS reads, "
        "pg_get_expr(p.polwithcheck, c.oid) AS writes "
        "FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid "
        "WHERE c.relname = 'product_prices'"
    )
    migrated = old.one(read)
    old.run(row_security_sql("product_prices"))
    assert migrated == old.one(read)
    assert migrated["relforcerowsecurity"] is True


def test_down_lists_what_it_drops_and_up_works_again(old):
    old.move("upgrade", AFTER)
    product = old.add(
        "products", name="Migration", usd_price="20.00", kind="service", position=1
    )
    old.add("product_prices", product_id=product, currency="KES", price="2500.00")

    said = old.move("downgrade", BEFORE)
    assert "dropping the fixed price of 'Migration', KES 2500.00" in said
    assert "the service 'Migration' becomes a product priced per seat" in said
    row = old.one("SELECT name, usd_per_seat_month FROM products")
    assert (row["name"], str(row["usd_per_seat_month"])) == ("Migration", "20.00")

    old.move("upgrade", AFTER)
    assert old.one("SELECT usd_price FROM products")["usd_price"] == 20
