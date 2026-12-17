"""Focused regression coverage for the final PR #33 report hardening."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from starlette.requests import Request

from app.common.dependencies import get_reports_service
from app.common.exceptions import BadRequestException
from app.common.report_document import Column, ReportDocument, ReportTable
from app.constants.enums import UserRole
from app.modules.reports import audit as report_audit
from app.modules.reports.schemas import TaxByTypeRow


def test_a_report_is_cut_off_before_or_while_it_is_written():
    table = ReportTable("Rows", [Column("Name")], ((f"Row {n}",) for n in range(3)))
    day = date(2026, 1, 1)
    document = ReportDocument(
        title="Sales report",
        slug="sales",
        organisation="Us",
        period_start=day,
        period_end=day,
        period_label="Jan 2026",
        compare_label=None,
        currency="KES",
        details=[],
        figures=[],
        tables=[table],
    )
    document.limit_rows(2, "narrow the period")
    rows = document.rows_of(table)
    assert [next(rows), next(rows)] == [("Row 0",), ("Row 1",)]
    with pytest.raises(BadRequestException, match="more than 2 rows; narrow"):
        next(rows)

    document.known_rows = 3
    with pytest.raises(BadRequestException):
        document.limit_rows(2, "narrow the period")


def test_tax_breakdown_requires_and_preserves_taxable_value():
    row = TaxByTypeRow(
        tax_type="vat_0",
        tax_rate=Decimal("0"),
        taxable_value=Decimal("1250.00"),
        tax_amount=Decimal("0.00"),
        document_count=2,
    )

    assert row.taxable_value == Decimal("1250.00")


class _FakeDialect:
    name = "postgresql"


class _FakeBind:
    dialect = _FakeDialect()


class _FakeSession:
    def __init__(self) -> None:
        self.transaction_active = True
        self.commits = 0
        self.rollbacks = 0
        self.connection_options: list[dict] = []
        self.statements: list[str] = []

    def in_transaction(self) -> bool:
        return self.transaction_active

    def commit(self) -> None:
        self.commits += 1
        self.transaction_active = False

    def rollback(self) -> None:
        self.rollbacks += 1
        self.transaction_active = False

    def get_bind(self):
        return _FakeBind()

    def connection(self, *, execution_options: dict):
        self.connection_options.append(execution_options)
        self.transaction_active = True
        return self

    def execute(self, statement):
        self.statements.append(str(statement))
        return None


def _request(path: str = "/api/v1/reports/sales/export") -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "query_string": (
                b"range=custom&dateFrom=2026-01-01&dateTo=2026-01-31&currency=KES"
            ),
            "headers": [],
        }
    )


def test_report_service_starts_postgres_repeatable_read_snapshot():
    db = _FakeSession()
    service = get_reports_service(db, SimpleNamespace())

    assert service.db is db
    assert db.commits == 1
    assert db.connection_options == [{"isolation_level": "REPEATABLE READ"}]
    assert db.statements == ["SET TRANSACTION READ ONLY"]


def test_report_audit_success_uses_same_session(monkeypatch):
    db = _FakeSession()
    request = _request()
    request.state.report_export_metrics = {"exported_data_row_count": 7}
    actor = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
    captured: dict = {}

    def append_audit(session, **kwargs):
        captured.update(kwargs)
        captured["session"] = session
        session.transaction_active = True

    monkeypatch.setattr(report_audit, "_append_audit", append_audit)
    dependency = report_audit.authorize_and_audit_report_access(request, db, actor)

    next(dependency)
    with pytest.raises(StopIteration):
        next(dependency)

    assert captured["session"] is db
    assert captured["payload"]["success"] is True
    assert captured["payload"]["export_metrics"] == {"exported_data_row_count": 7}
    assert db.commits == 2
    assert db.rollbacks == 0


def test_report_audit_failure_preserves_original_error(monkeypatch):
    db = _FakeSession()
    request = _request("/api/v1/reports/taxes")
    actor = SimpleNamespace(id=uuid4(), role=UserRole.MANAGER)
    captured: dict = {}

    def append_audit(session, **kwargs):
        captured.update(kwargs)
        captured["session"] = session
        session.transaction_active = True

    monkeypatch.setattr(report_audit, "_append_audit", append_audit)
    dependency = report_audit.authorize_and_audit_report_access(request, db, actor)

    next(dependency)
    original = RuntimeError("report failed")
    with pytest.raises(RuntimeError, match="report failed"):
        dependency.throw(original)

    assert captured["session"] is db
    assert captured["payload"]["success"] is False
    assert captured["payload"]["failure"] == "RuntimeError"
    assert db.rollbacks == 1
    assert db.commits == 1


def test_successful_report_fails_closed_and_removes_file_on_audit_error(
    monkeypatch, tmp_path: Path
):
    db = _FakeSession()
    request = _request()
    artifact = tmp_path / "report.xlsx"
    artifact.write_bytes(b"xlsx")
    request.state.report_export_path = str(artifact)
    actor = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)

    def fail_audit(*args, **kwargs):
        raise OSError("audit unavailable")

    monkeypatch.setattr(report_audit, "_append_audit", fail_audit)
    dependency = report_audit.authorize_and_audit_report_access(request, db, actor)

    next(dependency)
    with pytest.raises(OSError, match="audit unavailable"):
        next(dependency)

    assert not artifact.exists()
    assert db.rollbacks == 1
