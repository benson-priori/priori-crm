"""A database of its own for a migration test, beside the test one.

``template_at`` runs the real Alembic chain up to a revision once per module;
``copy_of`` gives each test a fresh copy of it with two organisations.
"""

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.engine import make_url

from tests.conftest import DATABASE_URL

API = Path(__file__).resolve().parents[1]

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


def _admin_sql(statement: str) -> None:
    admin = sa.create_engine(
        make_url(DATABASE_URL), isolation_level="AUTOCOMMIT", poolclass=sa.NullPool
    )
    with admin.connect() as connection:
        connection.execute(sa.text(statement))


@contextmanager
def _database(name: str, options: str = "") -> Iterator[sa.URL]:
    _admin_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    _admin_sql(f'CREATE DATABASE "{name}" {options}')
    try:
        yield make_url(DATABASE_URL).set(database=name)
    finally:
        _admin_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@contextmanager
def template_at(revision: str) -> Iterator[str]:
    """The name of an empty database at ``revision``."""
    name = f"{make_url(DATABASE_URL).database}_migration"
    with _database(name) as url:
        Scratch(url).move("upgrade", revision)
        yield name


@contextmanager
def copy_of(template: str, kind: type[Scratch] = Scratch) -> Iterator[Scratch]:
    """A copy of ``template`` holding the organisations ORG and OTHER_ORG."""
    with _database(f"{template}_copy", f'TEMPLATE "{template}"') as url:
        database = kind(url)
        for org, slug in ((ORG, "org-a"), (OTHER_ORG, "org-b")):
            database.run(
                "INSERT INTO owner_profiles (id, full_name, slug) VALUES (:i, :s, :s)",
                i=org,
                s=slug,
            )
        yield database
