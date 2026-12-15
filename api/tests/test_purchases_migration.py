"""The purchases migration, up and down, on a database of its own.

Runs the real Alembic chain in a scratch database beside the test one, with
the kind of data the previous revision held: orders paid in full, in part and
in another currency, with proof of payment, in two organisations.
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from tests.conftest import DATABASE_URL, USING_POSTGRES

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(not USING_POSTGRES, reason="migrations need PostgreSQL"),
]

API = Path(__file__).resolve().parents[1]
BEFORE, AFTER = "a1c2e3f4b5d6", "b2d3f4a5c6e7"

ORG = "00000000-0000-0000-0000-0000000000a1"
OTHER_ORG = "00000000-0000-0000-0000-0000000000b2"


class Scratch:
    def __init__(self, url):
        self.url = url.render_as_string(hide_password=False)
        self.engine = sa.create_engine(url, poolclass=sa.NullPool)

    def alembic(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(  # noqa: S603 - fixed arguments, our own interpreter
            [sys.executable, "-m", "alembic", *args],
            cwd=API,
            env={**os.environ, "DATABASE_URL": self.url},
            capture_output=True,
            text=True,
            check=False,
        )

    def move(self, *args: str) -> str:
        done = self.alembic(*args)
        assert done.returncode == 0, done.stderr
        return done.stderr

    def run(self, sql: str, **values):
        with self.engine.begin() as connection:
            connection.execute(sa.text("SET LOCAL app.rls_bypass = 'on'"))
            result = connection.execute(sa.text(sql), values)
            return [row._asdict() for row in result] if result.returns_rows else []

    def one(self, sql: str, **values) -> dict:
        (row,) = self.run(sql, **values)
        return row

    def add(self, table: str, **values) -> str:
        values = {"id": str(uuid.uuid4()), "owner_profile_id": ORG, **values}
        self.run(
            f"INSERT INTO {table} ({', '.join(values)}) "  # noqa: S608
            f"VALUES ({', '.join(f':{name}' for name in values)})",
            **values,
        )
        return values["id"]

    def order(self, number: int, vendor: str, total, *, paid=0, **values) -> str:
        org = values.pop("owner_profile_id", ORG)
        items = values.pop("items", [("Laptop", 1, total)])
        order = self.add(
            "purchase_orders",
            **{
                "owner_profile_id": org,
                "vendor_id": vendor,
                "po_number": f"PO-20260901-{number:03d}",
                "po_reference": f"PO-{number:04d}",
                "order_date": "2026-09-01",
                "delivery_date": "2026-09-10",
                "status": "sent",
                "currency": "KES",
                "subtotal": total,
                "total": total,
                "amount_paid": paid,
                "balance_due": total - paid,
                "created_at": f"2026-09-01 08:00:{number % 60:02d}+03",
                **values,
            },
        )
        for line, (name, quantity, price) in enumerate(items, start=1):
            self.add(
                "purchase_order_line_items",
                owner_profile_id=org,
                po_id=order,
                line_number=line,
                item_name=name,
                description="",
                quantity=quantity,
                unit_price=price,
                line_total=quantity * price,
                tax_type="no_tax",
            )
        return order

    def pay(self, order: str, amount, **values) -> str:
        return self.add(
            "purchase_order_payments",
            **{
                "po_id": order,
                "amount": amount,
                "payment_date": "2026-09-05",
                "currency": "KES",
                **values,
            },
        )


@pytest.fixture(scope="module")
def migrated_template():
    """An empty database at the previous revision, copied for each test."""
    url = make_url(DATABASE_URL)
    name = f"{url.database}_migration"
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT", poolclass=sa.NullPool)

    def sql(statement: str) -> None:
        with admin.connect() as connection:
            connection.execute(sa.text(statement))

    sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    sql(f'CREATE DATABASE "{name}"')
    try:
        Scratch(url.set(database=name)).move("upgrade", BEFORE)
        yield url, name, sql
    finally:
        sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def old(migrated_template):
    url, template, sql = migrated_template
    name = f"{template}_copy"
    sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    sql(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
    database = Scratch(url.set(database=name))
    for org, slug in ((ORG, "org-a"), (OTHER_ORG, "org-b")):
        database.run(
            "INSERT INTO owner_profiles (id, full_name, slug) VALUES (:i, :s, :s)",
            i=org,
            s=slug,
        )
    try:
        yield database
    finally:
        sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def vendor(old):
    return old.add("vendors", vendor_name="Acme Supplies", currency="KES")


def expense_of(database, order: str) -> dict:
    return database.one(
        "SELECT * FROM expenses WHERE purchase_order_id = :po", po=order
    )


class TestUpgrade:
    def test_a_paid_order_becomes_an_expense_that_carries_its_payments(
        self, old, vendor
    ):
        order = old.order(
            1,
            vendor,
            1160,
            subtotal=1000,
            tax_total=160,
            vat_enabled=True,
            vat_rate="0.16",
            paid=1160,
            status="paid",
            paid_at="2026-09-07 10:00+03",
            items=[("Laptop", 2, 400), ("Mouse", 1, 100), ("Bag", 1, 100)],
        )
        first = old.pay(order, 1000, reference="TRX-1", invoice_number="INV-77")
        old.pay(order, 160, payment_date="2026-09-07", notes="rest")

        old.move("upgrade", AFTER)

        expense = expense_of(old, order)
        assert expense["total_due"] == 1160
        assert expense["subtotal"] == 1000
        assert expense["tax_total"] == 160
        assert expense["vat_enabled"] is True
        assert expense["amount_paid"] == 1160
        assert expense["balance_due"] == 0
        assert expense["status"] == "pending"
        assert str(expense["expense_date"]) == "2026-09-01"
        assert str(expense["due_date"]) == "2026-09-10"
        assert expense["description"] == "PO-0001 · Laptop and 2 more items"
        assert expense["paid_at"] is not None

        payments = old.run(
            "SELECT * FROM expense_payments WHERE expense_id = :e "
            "ORDER BY payment_number",
            e=expense["id"],
        )
        assert [p["payment_number"] for p in payments] == ["VP-0001", "VP-0002"]
        assert str(payments[0]["id"]) == first
        assert payments[0]["amount"] == 1000
        assert payments[0]["reference"] == "TRX-1"
        assert payments[0]["invoice_number"] == "INV-77"
        assert payments[0]["original_amount"] is None
        assert payments[1]["notes"] == "rest"

        lines = old.run(
            "SELECT e.item_name, e.quantity, o.quantity_billed, o.quantity_received "
            "FROM expense_line_items e "
            "JOIN purchase_order_line_items o ON o.id = e.po_line_id "
            "WHERE e.expense_id = :e ORDER BY e.line_number",
            e=expense["id"],
        )
        assert [(x["item_name"], x["quantity"]) for x in lines] == [
            ("Laptop", 2),
            ("Mouse", 1),
            ("Bag", 1),
        ]
        assert all(x["quantity_billed"] == x["quantity"] for x in lines)
        assert all(x["quantity_received"] == 0 for x in lines)
        assert old.one("SELECT status FROM purchase_orders")["status"] == "sent"

    def test_a_part_paid_order_still_owes_the_rest(self, old, vendor):
        order = old.order(1, vendor, 1000, paid=400)
        old.pay(order, 400)
        old.move("upgrade", AFTER)
        expense = expense_of(old, order)
        assert (expense["amount_paid"], expense["balance_due"]) == (400, 600)

    def test_a_foreign_payment_keeps_what_was_paid(self, old, vendor):
        order = old.order(1, vendor, 13000, paid=12950)
        old.pay(order, 100, currency="USD", exchange_rate="129.5")
        old.move("upgrade", AFTER)
        payment = old.one("SELECT * FROM expense_payments")
        assert payment["amount"] == 12950
        assert payment["original_amount"] == 100
        assert payment["original_currency"] == "USD"
        assert float(payment["exchange_rate"]) == 129.5

    def test_proof_of_payment_moves_and_order_files_stay(self, old, vendor):
        order = old.order(1, vendor, 100, paid=100, status="paid")
        payment = old.pay(order, 100)
        file = {
            "po_id": order,
            "file_size_bytes": 10,
            "mime_type": "application/pdf",
        }
        quote = old.add(
            "purchase_order_documents", filename="quote.pdf", storage_key="q", **file
        )
        proof = old.add(
            "purchase_order_documents",
            filename="slip.pdf",
            storage_key="s",
            payment_id=payment,
            document_type="pop",
            source="payment_modal",
            **file,
        )
        linked = old.add(
            "purchase_order_documents", filename="old.pdf", storage_key="o", **file
        )
        old.run("UPDATE purchase_order_payments SET document_id = :d", d=linked)

        old.move("upgrade", AFTER)

        moved = old.run("SELECT * FROM expense_documents ORDER BY filename")
        assert [str(d["id"]) for d in moved] == [linked, proof]
        assert all(str(d["payment_id"]) == payment for d in moved)
        assert moved[1]["storage_key"] == "s"
        assert moved[1]["document_type"] == "pop"
        left = old.one("SELECT id FROM purchase_order_documents")
        assert str(left["id"]) == quote
        assert (
            str(old.one("SELECT document_id FROM expense_payments")["document_id"])
            == linked
        )

    def test_an_order_without_payments_stays_a_commitment(self, old, vendor):
        old.order(1, vendor, 500)
        old.order(2, vendor, 500, status="draft")
        old.move("upgrade", AFTER)
        assert old.run("SELECT 1 AS x FROM expenses") == []
        assert [
            r["status"]
            for r in old.run("SELECT status FROM purchase_orders ORDER BY po_number")
        ] == ["sent", "draft"]

    def test_numbers_carry_on_per_organisation(self, old, vendor):
        theirs = old.add(
            "vendors",
            vendor_name="Other",
            currency="KES",
            owner_profile_id=OTHER_ORG,
        )
        old.run(
            "INSERT INTO organisation_settings (owner_profile_id, section, value) "
            "VALUES (:o, 'documents', '{\"expense_prefix\": \"BILL\"}')",
            o=OTHER_ORG,
        )
        old.add(
            "expenses",
            vendor_id=vendor,
            expense_number="EXP-20260901-001",
            expense_reference="EXP-0007",
            expense_date="2026-09-01",
            due_date="2026-09-01",
            total_due=10,
            subtotal=10,
            balance_due=10,
        )
        mine = old.order(1, vendor, 100, paid=100, status="paid")
        old.pay(mine, 100)
        other = old.order(
            1, theirs, 100, paid=100, status="paid", owner_profile_id=OTHER_ORG
        )
        old.pay(other, 100, owner_profile_id=OTHER_ORG)

        old.move("upgrade", AFTER)

        assert expense_of(old, mine)["expense_reference"] == "EXP-0008"
        moved = expense_of(old, other)
        assert moved["expense_reference"] == "BILL-0001"
        assert str(moved["owner_profile_id"]) == OTHER_ORG
        assert [
            r["n"] for r in old.run("SELECT payment_number AS n FROM expense_payments")
        ] == ["VP-0001", "VP-0001"]
        assert [r["c"] for r in old.run("SELECT vendor_code AS c FROM vendors")] == [
            "VEN-0001",
            "VEN-0001",
        ]
        counter = old.one(
            "SELECT last_value FROM reference_sequences WHERE scope_key = :k",
            k=f"{ORG}:expense_reference_gen",
        )
        assert counter["last_value"] == 8

    def test_possible_repeats_are_listed_not_removed(self, old, vendor):
        old.add(
            "expenses",
            vendor_id=vendor,
            expense_number="EXP-20260901-001",
            expense_reference="EXP-0001",
            expense_date="2026-09-01",
            due_date="2026-09-01",
            total_due=100,
            subtotal=100,
            balance_due=100,
        )
        order = old.order(1, vendor, 100, paid=100, status="paid")
        old.pay(order, 100)

        log = old.move("upgrade", AFTER)

        assert "may repeat EXP-0001" in log
        assert old.one("SELECT count(*) AS n FROM expenses")["n"] == 2
        event = old.one(
            "SELECT after FROM audit_events "
            "WHERE action = 'converted_from_purchase_order'"
        )
        assert event["after"]["possible_duplicates"] == ["EXP-0001"]

    def test_old_expense_statuses_become_lifecycle_facts(self, old, vendor):
        for number, status in enumerate(("pending", "paid", "overdue", "canceled"), 1):
            expense = old.add(
                "expenses",
                vendor_id=vendor,
                expense_number=f"EXP-20260901-00{number}",
                expense_reference=f"EXP-000{number}",
                expense_date="2026-09-01",
                due_date="2026-09-01",
                status=status,
            )
            old.add(
                "expense_line_items",
                expense_id=expense,
                line_number=1,
                item_name="Internet",
                description="",
                quantity=1,
                unit_price=50,
                line_total=50,
                tax_type="vat_16",
                tax_amount=8,
            )
        old.move("upgrade", AFTER)
        rows = old.run(
            "SELECT status, description FROM expenses ORDER BY expense_number"
        )
        assert [r["status"] for r in rows] == ["pending"] * 3 + ["canceled"]
        assert {r["description"] for r in rows} == {"Internet"}
        assert old.one("SELECT DISTINCT taxable_value FROM expense_line_items") == {
            "taxable_value": 50
        }

    def test_new_tables_are_closed_to_other_organisations(self, old):
        old.move("upgrade", AFTER)
        rows = old.run(
            "SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity AS closed, "
            "EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid) AS policy "
            "FROM pg_class c WHERE c.relname IN "
            "('purchase_order_receipts', 'purchase_order_receipt_lines')"
        )
        assert len(rows) == 2
        assert all(row["closed"] and row["policy"] for row in rows)


class TestUpgradeRefuses:
    def refuse(self, old, *expected: str) -> None:
        done = old.alembic("upgrade", AFTER)
        assert done.returncode != 0
        for text in ("stopped and changed nothing", *expected):
            assert text in done.stderr
        assert (
            old.one("SELECT version_num FROM alembic_version")["version_num"] == BEFORE
        )

    def test_a_draft_with_payments(self, old, vendor):
        old.pay(old.order(4, vendor, 100, paid=50, status="draft"), 50)
        self.refuse(old, "PO-0004", "Draft purchase orders have payments")

    def test_paid_without_a_payment(self, old, vendor):
        old.order(5, vendor, 100, status="paid")
        self.refuse(old, "PO-0005", "marked paid without a payment")

    def test_payments_that_do_not_add_up(self, old, vendor):
        old.pay(old.order(6, vendor, 100, paid=60), 50)
        self.refuse(old, "PO-0006", "do not add up")

    def test_a_converted_bill(self, old, vendor):
        old.order(7, vendor, 100, converted_bill_id=str(uuid.uuid4()))
        self.refuse(old, "PO-0007", "converted bill")


class TestDowngrade:
    def test_it_puts_the_payments_back(self, old, vendor):
        paid = old.order(1, vendor, 13000, paid=13000, status="paid")
        payment = old.pay(paid, 100, currency="USD", exchange_rate="130")
        proof = old.add(
            "purchase_order_documents",
            po_id=paid,
            payment_id=payment,
            filename="slip.pdf",
            storage_key="s",
            file_size_bytes=10,
            mime_type="application/pdf",
        )
        old.run("UPDATE purchase_order_payments SET document_id = :d", d=proof)
        part = old.order(2, vendor, 1000, paid=400)
        old.pay(part, 400)
        old.order(3, vendor, 700)

        tables = (
            "SELECT id, status, total, amount_paid, balance_due, paid_at "
            "FROM purchase_orders ORDER BY po_number",
            "SELECT * FROM purchase_order_payments ORDER BY id",
            "SELECT * FROM purchase_order_documents ORDER BY id",
        )
        before = [old.run(sql) for sql in tables]

        old.move("upgrade", AFTER)
        old.move("downgrade", BEFORE)

        def unordered(rows: list[dict]) -> list[dict]:
            return [dict(sorted(row.items())) for row in rows]

        assert [unordered(old.run(sql)) for sql in tables] == [
            unordered(rows) for rows in before
        ]
        assert old.one("SELECT count(*) AS n FROM expenses")["n"] == 0
        old.move("upgrade", AFTER)

    def test_it_restores_shown_expense_statuses(self, old, vendor):
        for number, (due, total, paid) in enumerate(
            (("2020-01-02", 10, 0), ("2099-01-01", 10, 0), ("2020-01-02", 10, 10)), 1
        ):
            old.add(
                "expenses",
                vendor_id=vendor,
                expense_number=f"EXP-20260901-00{number}",
                expense_reference=f"EXP-000{number}",
                expense_date="2020-01-01",
                due_date=due,
                subtotal=total,
                total_due=total,
                amount_paid=paid,
                balance_due=total - paid,
            )
        old.move("upgrade", AFTER)
        old.move("downgrade", BEFORE)
        assert [
            r["status"]
            for r in old.run("SELECT status FROM expenses ORDER BY expense_number")
        ] == ["overdue", "pending", "paid"]

    @pytest.mark.parametrize(
        "change",
        [
            "UPDATE purchase_orders SET status = 'approved'",
            "UPDATE purchase_orders SET discount_percentage = 5",
            "INSERT INTO purchase_order_receipts (owner_profile_id, po_id, received_on) "
            "SELECT owner_profile_id, id, order_date FROM purchase_orders",
            "UPDATE vendors SET payment_terms_days = 14",
            "UPDATE vendors SET category = 'Travel'",
        ],
    )
    def test_it_stops_at_what_the_old_schema_cannot_hold(self, old, vendor, change):
        old.order(1, vendor, 100)
        old.move("upgrade", AFTER)
        old.run(change)
        done = old.alembic("downgrade", BEFORE)
        assert done.returncode != 0
        assert "stopped and changed nothing" in done.stderr
        assert (
            old.one("SELECT version_num FROM alembic_version")["version_num"] == AFTER
        )
