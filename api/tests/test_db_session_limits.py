"""Session limits sent to PostgreSQL with every pooled connection.

A request that waits forever (on a lock, or on a statement that never returns)
pins its worker process. On the cPanel staging host, with a handful of workers,
that exhausted the account's process limit. The limits turn such waits into
errors, so the worker is released.
"""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app.common.database import session_limits_connect_args
from app.lib.config import settings
from tests.conftest import DATABASE_URL, USING_POSTGRES


def _set_limits(monkeypatch, statement=0, lock=0, idle=0):
    monkeypatch.setattr(settings, "DB_STATEMENT_TIMEOUT_MS", statement)
    monkeypatch.setattr(settings, "DB_LOCK_TIMEOUT_MS", lock)
    monkeypatch.setattr(settings, "DB_IDLE_IN_TRANSACTION_TIMEOUT_MS", idle)


def test_no_limits_send_no_options(monkeypatch):
    _set_limits(monkeypatch)
    assert session_limits_connect_args() == {}


def test_only_the_limits_that_are_set_are_sent(monkeypatch):
    _set_limits(monkeypatch, statement=30000, idle=60000)
    assert session_limits_connect_args() == {
        "options": (
            "-c statement_timeout=30000 -c idle_in_transaction_session_timeout=60000"
        )
    }


@pytest.mark.skipif(not USING_POSTGRES, reason="Requires PostgreSQL")
def test_limits_reach_the_server_and_cancel_a_long_statement(monkeypatch):
    _set_limits(monkeypatch, statement=200, lock=100, idle=60000)
    engine = create_engine(DATABASE_URL, connect_args=session_limits_connect_args())
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SHOW lock_timeout")).scalar() == "100ms"
            assert (
                conn.execute(text("SHOW idle_in_transaction_session_timeout")).scalar()
                == "1min"
            )
            with pytest.raises(OperationalError, match="statement timeout"):
                conn.execute(text("SELECT pg_sleep(2)"))
    finally:
        engine.dispose()
