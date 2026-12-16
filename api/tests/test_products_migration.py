"""The products migration: its pure helpers and the data seed/cleanup.

The migration module is loaded by path (a migration is not importable by
name). ``_seed_and_clean`` runs on a test-database connection whose schema
comes from ``create_all`` (it has ``products`` and ``organisation_settings``).
Row-level security is bypassed for the raw SQL, as the migration itself does.
"""

import importlib.util
import json
import logging
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
import sqlalchemy as sa

from app.modules.owner.models import OwnerProfile
from tests.conftest import DESIGN_CATALOGUE, engine

PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "2026_10_01_1000-8e9f0a1b2c3d_create_products_module.py"
)
_spec = importlib.util.spec_from_file_location("_products_migration", PATH)
migration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migration)


# Pure helpers


@pytest.mark.no_db
class TestPrice:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("6", Decimal("6.00")),
            (12.5, Decimal("12.50")),
            (Decimal("9999999999.99"), Decimal("9999999999.99")),
        ],
    )
    def test_good_prices(self, raw, expected):
        assert migration._price(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            None,
            True,
            False,
            0,
            "0",
            "0.004",
            -1,
            "-3.50",
            "abc",
            "",
            "NaN",
            "Infinity",
            [],
            {},
            "10000000000.00",
        ],
    )
    def test_unusable_prices_are_none(self, raw):
        assert migration._price(raw) is None


@pytest.mark.no_db
class TestUsableEntries:
    def test_trims_and_keeps_order(self):
        entries = migration._usable_entries(
            [
                {"name": "  Alpha ", "usd_per_seat_month": "1"},
                {"name": "Beta", "usd_per_seat_month": 2.5},
            ]
        )
        assert entries == [("Alpha", Decimal("1.00")), ("Beta", Decimal("2.50"))]

    def test_dedupes_case_insensitively_keeping_the_first(self):
        entries = migration._usable_entries(
            [
                {"name": "Alpha", "usd_per_seat_month": "1"},
                {"name": " ALPHA ", "usd_per_seat_month": "9"},
            ]
        )
        assert entries == [("Alpha", Decimal("1.00"))]

    def test_skips_bad_entries(self):
        entries = migration._usable_entries(
            [
                "not a dict",
                {"usd_per_seat_month": "1"},
                {"name": 5, "usd_per_seat_month": "1"},
                {"name": "  ", "usd_per_seat_month": "1"},
                {"name": "Zero", "usd_per_seat_month": 0},
                {"name": "Negative", "usd_per_seat_month": "-1"},
                {"name": "Text", "usd_per_seat_month": "free"},
                {"name": "Bool", "usd_per_seat_month": True},
                {"name": "Missing"},
                {"name": "Good", "usd_per_seat_month": "3"},
            ]
        )
        assert entries == [("Good", Decimal("3.00"))]

    def test_accepts_the_camel_case_price_key(self):
        entries = migration._usable_entries([{"name": "Camel", "usdPerSeatMonth": "4"}])
        assert entries == [("Camel", Decimal("4.00"))]

    def test_not_a_list_is_empty(self):
        assert migration._usable_entries(None) == []
        assert migration._usable_entries({"name": "x"}) == []

    def test_caps_at_the_maximum_number_of_products(self):
        catalogue = [
            {"name": f"P{i}", "usd_per_seat_month": "1"} for i in range(1, 131)
        ]
        entries = migration._usable_entries(catalogue)
        assert len(entries) == 100
        assert entries[0][0] == "P1"
        assert entries[-1][0] == "P100"

    def test_skipped_entries_are_logged_with_organisation_and_reason(self, caplog):
        organisation = uuid.uuid4()
        with caplog.at_level(logging.WARNING, logger="alembic.runtime.migration"):
            migration._usable_entries(
                [
                    {"name": "Alpha", "usd_per_seat_month": "1"},
                    {"name": "alpha", "usd_per_seat_month": "1"},
                    {"name": "Bad", "usd_per_seat_month": "x"},
                    {"name": " ", "usd_per_seat_month": "1"},
                ],
                organisation,
            )
        messages = [record.getMessage() for record in caplog.records]
        assert len(messages) == 3
        assert all(str(organisation) in message for message in messages)
        assert any("duplicate" in message for message in messages)
        assert any("'Bad'" in message for message in messages)
        assert any("blank" in message for message in messages)


# The seed and the settings cleanup, on the database


@pytest.fixture
def bind():
    """A connection in one transaction with row-level security bypassed."""
    with engine.connect() as connection:
        transaction = connection.begin()
        connection.execute(sa.text("SELECT set_config('app.rls_bypass', 'on', true)"))
        # The column's name at this revision; a later one renamed it.
        connection.execute(
            sa.text("ALTER TABLE products RENAME usd_price TO usd_per_seat_month")
        )
        yield connection
        transaction.rollback()


def _organisation(bind, slug: str):
    organisation = uuid.uuid4()
    bind.execute(
        OwnerProfile.__table__.insert().values(
            id=organisation, full_name=slug.title(), slug=slug
        )
    )
    return organisation


def _store(bind, organisation, section: str, value: dict) -> None:
    bind.execute(
        sa.text(
            "INSERT INTO organisation_settings (owner_profile_id, section, value) "
            "VALUES (:org, :section, CAST(:value AS json))"
        ),
        {"org": organisation, "section": section, "value": json.dumps(value)},
    )


def _section(bind, organisation, section: str):
    row = bind.execute(
        sa.text(
            "SELECT value FROM organisation_settings "
            "WHERE owner_profile_id = :org AND section = :section"
        ),
        {"org": organisation, "section": section},
    ).first()
    if row is None:
        return None
    value = row[0]
    return json.loads(value) if isinstance(value, str) else value


def _catalogue(bind, organisation) -> list[tuple]:
    return [
        tuple(row)
        for row in bind.execute(
            sa.text(
                "SELECT position, name, usd_per_seat_month, status FROM products "
                "WHERE owner_profile_id = :org ORDER BY position"
            ),
            {"org": organisation},
        )
    ]


def _version(bind, organisation) -> int:
    return bind.execute(
        sa.text("SELECT settings_version FROM owner_profiles WHERE id = :org"),
        {"org": organisation},
    ).scalar_one()


def _entries(*pairs):
    return [{"name": name, "usd_per_seat_month": price} for name, price in pairs]


class TestSeedAndClean:
    def test_nothing_stored_gets_the_design_catalogue(self, bind):
        org = _organisation(bind, "plain")
        migration._seed_and_clean(bind)
        assert _catalogue(bind, org) == [
            (position, name, Decimal(price), "active")
            for position, (name, price) in enumerate(DESIGN_CATALOGUE, start=1)
        ]

    def test_a_stored_products_catalogue_wins_over_sales_desk(self, bind):
        org = _organisation(bind, "stored")
        _store(
            bind,
            org,
            "products",
            {"catalogue": _entries(("Mine", "5"), ("Also", "6.5"))},
        )
        _store(bind, org, "sales_desk", {"catalogue": _entries(("Legacy", "9"))})
        migration._seed_and_clean(bind)
        assert _catalogue(bind, org) == [
            (1, "Mine", Decimal("5.00"), "active"),
            (2, "Also", Decimal("6.50"), "active"),
        ]

    def test_the_sales_desk_catalogue_is_used_when_products_has_none(self, bind):
        org = _organisation(bind, "legacy")
        _store(bind, org, "products", {"annual_billing_discount_pct": 10})
        _store(bind, org, "sales_desk", {"catalogue": _entries(("Legacy", "9"))})
        migration._seed_and_clean(bind)
        assert _catalogue(bind, org) == [(1, "Legacy", Decimal("9.00"), "active")]

    def test_an_unusable_stored_catalogue_falls_back_to_the_design_one(self, bind):
        org = _organisation(bind, "broken")
        _store(bind, org, "products", {"catalogue": _entries(("Free", "0"), ("", "3"))})
        migration._seed_and_clean(bind)
        assert [row[1] for row in _catalogue(bind, org)] == [
            name for name, _ in DESIGN_CATALOGUE
        ]

    def test_positions_follow_list_order_after_skips(self, bind):
        org = _organisation(bind, "ordered")
        _store(
            bind,
            org,
            "products",
            {
                "catalogue": _entries(
                    ("C", "3"), ("bad", "x"), ("A", "1"), ("c", "7"), ("B", "2")
                )
            },
        )
        migration._seed_and_clean(bind)
        assert [(row[0], row[1]) for row in _catalogue(bind, org)] == [
            (1, "C"),
            (2, "A"),
            (3, "B"),
        ]

    def test_stale_catalogue_keys_are_removed_and_empty_rows_deleted(self, bind):
        org = _organisation(bind, "tidy")
        _store(bind, org, "products", {"catalogue": _entries(("Mine", "5"))})
        _store(
            bind,
            org,
            "sales_desk",
            {"catalogue": _entries(("Old", "1")), "annual_billing_discount_pct": 20},
        )
        migration._seed_and_clean(bind)
        assert _section(bind, org, "products") is None
        assert _section(bind, org, "sales_desk") == {"annual_billing_discount_pct": 20}

    def test_a_products_discount_moves_when_sales_desk_has_none(self, bind):
        org = _organisation(bind, "moves")
        before = _version(bind, org)
        _store(
            bind,
            org,
            "products",
            {"annual_billing_discount_pct": 12, "catalogue": _entries(("Mine", "5"))},
        )
        _store(bind, org, "sales_desk", {"catalogue": _entries(("Old", "1"))})
        migration._seed_and_clean(bind)
        assert _section(bind, org, "sales_desk") == {"annual_billing_discount_pct": 12}
        assert _section(bind, org, "products") is None
        assert _version(bind, org) == before + 1

    def test_a_discount_moves_into_a_missing_sales_desk_row(self, bind):
        org = _organisation(bind, "newrow")
        _store(bind, org, "products", {"annual_billing_discount_pct": 8})
        migration._seed_and_clean(bind)
        assert _section(bind, org, "sales_desk") == {"annual_billing_discount_pct": 8}
        assert _section(bind, org, "products") is None

    def test_an_existing_sales_desk_discount_is_kept(self, bind):
        org = _organisation(bind, "keeps")
        before = _version(bind, org)
        _store(bind, org, "products", {"annual_billing_discount_pct": 12})
        _store(bind, org, "sales_desk", {"annual_billing_discount_pct": 20})
        migration._seed_and_clean(bind)
        assert _section(bind, org, "sales_desk") == {"annual_billing_discount_pct": 20}
        assert _section(bind, org, "products") is None
        assert _version(bind, org) == before

    def test_settings_version_is_bumped_only_where_a_discount_moved(self, bind):
        mover = _organisation(bind, "mover")
        other = _organisation(bind, "other")
        untouched = _organisation(bind, "untouched")
        _store(bind, mover, "products", {"annual_billing_discount_pct": 5})
        _store(bind, other, "products", {"catalogue": _entries(("Mine", "5"))})
        versions = {org: _version(bind, org) for org in (mover, other, untouched)}
        migration._seed_and_clean(bind)
        assert _version(bind, mover) == versions[mover] + 1
        assert _version(bind, other) == versions[other]
        assert _version(bind, untouched) == versions[untouched]

    def test_a_section_that_needs_no_change_is_not_rewritten(self, bind):
        org = _organisation(bind, "still")
        _store(bind, org, "sales_desk", {"annual_billing_discount_pct": 20})
        bind.execute(
            sa.text(
                "UPDATE organisation_settings SET updated_at = '2020-01-01T00:00:00+00' "
                "WHERE owner_profile_id = :org"
            ),
            {"org": org},
        )
        migration._seed_and_clean(bind)
        stamp = bind.execute(
            sa.text(
                "SELECT updated_at FROM organisation_settings "
                "WHERE owner_profile_id = :org"
            ),
            {"org": org},
        ).scalar_one()
        assert stamp.year == 2020

    def test_running_it_again_changes_nothing(self, bind):
        org = _organisation(bind, "twice")
        _store(
            bind,
            org,
            "products",
            {"annual_billing_discount_pct": 12, "catalogue": _entries(("Mine", "5"))},
        )
        migration._seed_and_clean(bind)
        first_catalogue = _catalogue(bind, org)
        first_version = _version(bind, org)
        first_sales_desk = _section(bind, org, "sales_desk")
        count = bind.execute(sa.text("SELECT count(*) FROM products")).scalar_one()

        migration._seed_and_clean(bind)

        assert _catalogue(bind, org) == first_catalogue
        assert _version(bind, org) == first_version
        assert _section(bind, org, "sales_desk") == first_sales_desk
        assert (
            bind.execute(sa.text("SELECT count(*) FROM products")).scalar_one() == count
        )

    def test_each_organisation_is_seeded_on_its_own(self, bind):
        one = _organisation(bind, "one")
        two = _organisation(bind, "two")
        _store(bind, one, "products", {"catalogue": _entries(("Only one", "1"))})
        migration._seed_and_clean(bind)
        assert [row[1] for row in _catalogue(bind, one)] == ["Only one"]
        assert len(_catalogue(bind, two)) == len(DESIGN_CATALOGUE)
