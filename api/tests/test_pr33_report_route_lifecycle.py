"""Route-level regressions for report export file lifecycle."""

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from openpyxl import load_workbook

import app.modules.reports.audit as report_audit
import app.modules.reports.exports as exports
from app.common.audit import AuditEvent
from app.common.dependencies import get_current_user
from app.common.excel import ExcelExporter
from app.constants.enums import UserRole
from app.main import app
from tests.sales_helpers import day, make_customer, make_invoice


@pytest.fixture(autouse=True)
def admin():
    actor = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
    app.dependency_overrides[get_current_user] = lambda: actor
    yield
    app.dependency_overrides.pop(get_current_user, None)


def _params() -> dict[str, str]:
    return {
        "range": "custom",
        "dateFrom": day(-5).isoformat(),
        "dateTo": day(0).isoformat(),
        "currency": "KES",
    }


def _a_sale(db) -> None:
    make_invoice(db, make_customer(db, "Acme"), sent=True, dated=-1)


def test_successful_export_returns_workbook_and_deletes_file(
    client,
    db,
    monkeypatch,
    tmp_path: Path,
):
    artifact = tmp_path / "sales.xlsx"
    monkeypatch.setattr(exports, "_temporary_path", lambda _: str(artifact))
    _a_sale(db)
    response = client.get("/api/v1/reports/sales/export", params=_params())

    assert response.status_code == 200
    assert not artifact.exists()

    workbook = load_workbook(
        BytesIO(response.content),
        read_only=True,
        data_only=False,
    )
    assert list(workbook["Transactions"].values)[1][3] == "Acme"

    event = db.query(AuditEvent).filter(AuditEvent.action == "report_export").one()
    assert event.after["export_metrics"] == {
        "exported_data_row_count": 2
    }  # the invoice and its customer


def test_export_generation_failure_removes_partial_file(
    client,
    monkeypatch,
    tmp_path: Path,
):
    artifact = tmp_path / "failed.xlsx"
    monkeypatch.setattr(exports, "_temporary_path", lambda _: str(artifact))

    def fail_export(*args, destination=None, **kwargs):
        assert destination is not None
        Path(destination).write_bytes(b"partial")
        raise RuntimeError("boom")

    monkeypatch.setattr(ExcelExporter, "export_report", fail_export)
    with pytest.raises(RuntimeError, match="boom"):
        client.get("/api/v1/reports/sales/export", params=_params())

    assert not artifact.exists()


def test_audit_failure_blocks_response_and_removes_file(
    client,
    monkeypatch,
    tmp_path: Path,
):
    artifact = tmp_path / "audit-failed.xlsx"
    monkeypatch.setattr(exports, "_temporary_path", lambda _: str(artifact))

    def fail_audit(*args, **kwargs):
        raise OSError("audit down")

    monkeypatch.setattr(report_audit, "_append_audit", fail_audit)
    with pytest.raises(OSError, match="audit down"):
        client.get("/api/v1/reports/sales/export", params=_params())

    assert not artifact.exists()
