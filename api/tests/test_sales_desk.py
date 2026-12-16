"""Sales Desk analytics backend (issue #45).

Covers:
- dashboard empty state (zeroed KPIs, 12 zero-filled months, empty panels);
- KPI / stage-panel math against the Dashboard.svg design numbers;
- parked deals excluded from ALL open aggregates ;
- won/lost this period (current org-local quarter) + rep-vs-quota panel
  using the NEW quarterly-target owner setting;
- stage probabilities configurable via owner settings (and consistent with
  the deal responses' weighted_value);
- bookings rolling 12-month window: labels, org-local close-date grouping,
  USD conversion;
- owner filtering across dashboard and notifications;
- notifications: grouped counts and bell total == sum of groups;
- CSV exports: columns, active filters honoured, server-side escaping
  (formula-injection neutralised), preflight row limits, temp-file cleanup
  on success AND on every failure path, fail-closed same-session audit
  (audit failure blocks the response and removes the file);
- the read-snapshot dependency (REPEATABLE READ + READ ONLY on PostgreSQL)
  and snapshot consistency under concurrent writes (PostgreSQL-marked).
"""

import csv
import io
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.modules.sales_desk.audit as sales_desk_audit
import app.modules.sales_desk.router as sales_desk_router
from app.common.audit import AuditEvent
from app.common.dependencies import get_current_user, get_sales_desk_service
from app.common.fx import convert_from_usd, usd_equivalent
from app.common.reporting_time import reporting_date, reporting_timezone
from app.constants.enums import (
    Currency,
    DealLostReason,
    DealStage,
    DealStatus,
    UserRole,
)
from app.lib.config import settings
from app.main import app
from app.modules.deals.schemas import DealCloseRequest
from app.modules.deals.service import DealService
from app.modules.members.models import OrganisationMembership
from app.modules.nurture.schemas import NurtureProspectCreate
from app.modules.nurture.service import NurtureService
from app.modules.sales_desk.service import (
    PIPELINE_EXPORT_COLUMNS,
    SalesDeskService,
)
from app.modules.settings.service import SettingsService
from tests.conftest import create_organisation
from tests.desk import company_of, join, make_customer, make_deal, make_person

API = "/api/v1/sales-desk"


# Helpers


def _make_customer(db, name="Baraka Logistics", owner=None):
    """A customer with its Sales Desk company."""
    customer = make_customer(db, name)
    customer.owner_id = owner.id if owner else None
    company_of(db, customer)
    return customer


def _deal_svc(db, owner) -> DealService:
    return DealService(db, current_user=owner)


def _advance_to(db, owner, deal, target: DealStage):
    return _deal_svc(db, owner).move(deal.id, target)


def _set_activity_days_ago(db, deal, days: int) -> None:
    """Backdate every activity record of a deal (age/idle fixtures)."""
    target = reporting_date() - timedelta(days=days)
    for activity in deal.activities:
        activity.activity_date = target
    db.flush()


def _mark_synced(db, customer) -> None:
    for profile in customer.billing_profiles:
        profile.synced = True
    db.flush()


def _svc(db) -> SalesDeskService:
    return SalesDeskService(db)


def _install_actor(user) -> None:
    actor = SimpleNamespace(id=user.id, role=UserRole.ADMIN)
    app.dependency_overrides[get_current_user] = lambda: actor


def _clear_actor() -> None:
    app.dependency_overrides.pop(get_current_user, None)


def _parse_csv(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text)))


# Dashboard


def test_dashboard_empty_state(db):
    dashboard = _svc(db).get_dashboard()

    assert dashboard.currency == "USD"
    kpis = dashboard.kpis
    assert kpis.pipeline_weighted.value == Decimal("0.00")
    assert kpis.pipeline_weighted.open_deal_count == 0
    assert kpis.total_arr_pipeline.value == Decimal("0.00")
    assert kpis.won_this_period.value == Decimal("0.00")
    assert kpis.won_this_period.deal_count == 0
    assert kpis.lost_this_period.value == Decimal("0.00")
    assert kpis.lost_this_period.deal_count == 0

    assert len(dashboard.bookings_12_months) == 12
    assert all(
        month.won_value == Decimal("0.00") and month.lost_value == Decimal("0.00")
        for month in dashboard.bookings_12_months
    )

    assert len(dashboard.pipeline_by_stage) == 4
    assert all(
        line.value == Decimal("0.00") and line.deal_count == 0 and line.share == 0.0
        for line in dashboard.pipeline_by_stage
    )
    assert dashboard.rep_quota == []
    assert dashboard.recent_companies == []


def test_dashboard_kpis_match_design_numbers(db):
    """Dashboard.svg: $46,530 weighted / $72,180 total over the 4 stages."""
    owner = make_person(db)
    customer = _make_customer(db)

    make_deal(db, owner, customer, value=Decimal("2700.00"))
    q = make_deal(db, owner, customer, value=Decimal("5760.00"))
    _advance_to(db, owner, q, DealStage.QUALIFICATION)
    p = make_deal(db, owner, customer, value=Decimal("11880.00"))
    _advance_to(db, owner, p, DealStage.PROPOSAL_QUOTE)
    n = make_deal(db, owner, customer, value=Decimal("51840.00"))
    _advance_to(db, owner, n, DealStage.NEGOTIATION)

    dashboard = _svc(db).get_dashboard()

    assert dashboard.kpis.pipeline_weighted.value == Decimal("46530.00")
    assert dashboard.kpis.pipeline_weighted.open_deal_count == 4
    assert dashboard.kpis.total_arr_pipeline.value == Decimal("72180.00")

    by_stage = {line.stage: line for line in dashboard.pipeline_by_stage}
    assert by_stage[DealStage.ACTIVATION].value == Decimal("2700.00")
    assert by_stage[DealStage.ACTIVATION].deal_count == 1
    assert by_stage[DealStage.ACTIVATION].stage_label == "Activation"
    assert by_stage[DealStage.NEGOTIATION].value == Decimal("51840.00")
    assert by_stage[DealStage.NEGOTIATION].share == pytest.approx(
        51840 / 72180, abs=1e-4
    )
    assert sum(line.deal_count for line in dashboard.pipeline_by_stage) == 4


def test_dashboard_converts_kes_values_to_usd(db):
    owner = make_person(db)
    customer = _make_customer(db)
    make_deal(db, owner, customer, value=Decimal("129500.00"), currency="KES")

    dashboard = _svc(db).get_dashboard()

    assert dashboard.kpis.total_arr_pipeline.value == Decimal("1000.00")
    assert dashboard.kpis.pipeline_weighted.value == Decimal("100.00")


def test_parked_deals_excluded_from_open_aggregates(db):
    owner = make_person(db)
    customer = _make_customer(db)
    make_deal(db, owner, customer, value=Decimal("1000.00"))
    parked = make_deal(db, owner, customer, value=Decimal("9000.00"))
    _deal_svc(db, owner).park(
        parked.id, reporting_date() + timedelta(days=30), "Budget frozen."
    )

    service = _svc(db)
    dashboard = service.get_dashboard()
    assert dashboard.kpis.pipeline_weighted.open_deal_count == 1
    assert dashboard.kpis.total_arr_pipeline.value == Decimal("1000.00")
    assert dashboard.kpis.pipeline_weighted.value == Decimal("100.00")
    assert sum(line.deal_count for line in dashboard.pipeline_by_stage) == 1


def test_won_lost_this_period_and_rep_quota(db):
    owner = make_person(db)
    other = make_person(db, first="Michael", last="Wafula")
    customer = _make_customer(db)

    won = make_deal(db, owner, customer, value=Decimal("136800.00"))
    _advance_to(db, owner, won, DealStage.NEGOTIATION)
    _deal_svc(db, owner).close(won.id, DealCloseRequest(result="won", note="Signed."))
    lost = make_deal(db, other, customer, value=Decimal("5250.00"))
    _deal_svc(db, other).close(
        lost.id,
        DealCloseRequest(
            result="lost", reason=DealLostReason.PRICE_TOO_HIGH, note="Too expensive."
        ),
    )

    # Configure a quarterly target for `owner`; `other` uses the default.
    _save_sales_desk(db, repTargets={str(owner.id): "90000.00"})

    dashboard = _svc(db).get_dashboard()
    assert dashboard.kpis.won_this_period.value == Decimal("136800.00")
    assert dashboard.kpis.won_this_period.deal_count == 1
    assert dashboard.kpis.lost_this_period.value == Decimal("5250.00")
    assert dashboard.kpis.lost_this_period.deal_count == 1

    lines = {line.user.id: line for line in dashboard.rep_quota}
    assert set(lines) == {owner.id, other.id}
    assert lines[owner.id].won_value == Decimal("136800.00")
    assert lines[owner.id].quota == Decimal("90000.00")
    assert lines[owner.id].percent == pytest.approx(136800 / 90000, abs=1e-4)
    assert lines[other.id].won_value == Decimal("0.00")
    assert lines[other.id].quota == Decimal("90000.00")  # built-in default
    assert lines[other.id].percent == 0.0
    assert lines[owner.id].user.initials == "TK"


def _save_sales_desk(db, **value) -> None:
    """Save Settings > Sales Desk as an admin (camelCase, like the API)."""
    admin = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
    SettingsService(db, current_user=admin).save_section("sales_desk", value)
    db.flush()


def test_stage_probabilities_setting_drives_weighted_values(db):
    owner = make_person(db)
    customer = _make_customer(db)
    deal = make_deal(db, owner, customer, value=Decimal("1000.00"))

    _save_sales_desk(
        db,
        stageProbabilities={
            "activation": "0.20",
            "qualification": "0.40",
            "proposal_quote": "0.60",
            "negotiation": "0.80",
        },
    )

    dashboard = _svc(db).get_dashboard()
    assert dashboard.kpis.pipeline_weighted.value == Decimal("200.00")

    # The deal response derives its weighted_value from the SAME setting.
    response = _deal_svc(db, owner).build_response(deal)
    assert response.weighted_value == Decimal("200.00")


def test_bookings_rolling_window_labels_and_close_date_grouping(db):
    owner = make_person(db)
    customer = _make_customer(db)

    recent = make_deal(db, owner, customer, value=Decimal("1295.00"), currency="KES")
    _deal_svc(db, owner).close(
        recent.id, DealCloseRequest(result="won", note="Signed.")
    )
    older = make_deal(db, owner, customer, value=Decimal("500.00"))
    _deal_svc(db, owner).close(
        older.id,
        DealCloseRequest(
            result="lost", reason=DealLostReason.PRICE_TOO_HIGH, note="Too expensive."
        ),
    )
    older_closed_at = datetime.now(UTC) - timedelta(days=62)
    older.closed_at = older_closed_at
    db.flush()

    dashboard = _svc(db).get_dashboard()
    months = dashboard.bookings_12_months
    assert len(months) == 12

    today = reporting_date()
    assert months[-1].label == today.strftime("%b")
    assert months[-1].won_value == usd_equivalent(Decimal("1295.00"), "KES")
    assert months[-1].lost_value == Decimal("0.00")

    older_local = older_closed_at.astimezone(reporting_timezone()).date()
    older_line = next(m for m in months if m.label == older_local.strftime("%b"))
    assert older_line.lost_value == Decimal("500.00")

    total_lost = sum((m.lost_value for m in months), Decimal("0"))
    assert total_lost == Decimal("500.00")


def test_dashboard_owner_filter(db):
    owner = make_person(db)
    other = make_person(db, first="Joy", last="Nduta")
    customer = _make_customer(db, owner=owner)
    make_deal(db, owner, customer, value=Decimal("1000.00"))
    make_deal(db, other, customer, value=Decimal("4000.00"))

    dashboard = _svc(db).get_dashboard(owner.id)
    assert dashboard.kpis.total_arr_pipeline.value == Decimal("1000.00")
    assert dashboard.kpis.pipeline_weighted.open_deal_count == 1
    assert [line.user.id for line in dashboard.rep_quota] == [owner.id]
    # Companies are owner-filtered through the account owner.
    assert [c.name for c in dashboard.recent_companies] == [customer.company_name]


def test_recent_companies_panel(db):
    older = _make_customer(db, name="Savannah Microfinance")
    company_of(db, older).created_at = datetime.now(UTC) - timedelta(days=30)
    db.flush()
    newest = _make_customer(db, name="Baraka Logistics")

    companies = _svc(db).get_dashboard().recent_companies
    assert [c.name for c in companies] == ["Baraka Logistics", "Savannah Microfinance"]
    assert companies[0].contact == "Alice Wanjiru"
    assert companies[0].currency == (newest.primary_currency or newest.currency)
    assert companies[0].created_date == reporting_date()


# Notifications


def test_notifications_empty_state(db):
    counts = _svc(db).get_notifications()
    assert counts.total == 0
    assert counts.companies_unsynced == 0
    assert counts.future_pipeline_due == 0
    assert counts.upcoming == 0
    assert counts.stale_deals == 0


def test_notifications_groups_and_bell_total(db):
    owner = make_person(db)
    # Two companies: one left unsynced (both profiles start unsynced), one
    # fully synced — companies_unsynced counts companies, not profiles.
    unsynced_customer = _make_customer(db, name="Unsynced Co")
    synced_customer = _make_customer(db, name="Synced Co")
    _mark_synced(db, synced_customer)

    nurture = NurtureService(db)
    due_prospect = nurture.create(
        NurtureProspectCreate(company="Due Nurture Ltd", owner_id=owner.id)
    )
    due_prospect.engage_on = reporting_date()
    upcoming_prospect = nurture.create(
        NurtureProspectCreate(company="Upcoming Nurture Ltd", owner_id=owner.id)
    )
    upcoming_prospect.engage_on = reporting_date() + timedelta(days=7)
    db.flush()

    parked_due = make_deal(db, owner, unsynced_customer, value=Decimal("100.00"))
    _deal_svc(db, owner).park(
        parked_due.id, reporting_date() + timedelta(days=30), "Wait for budget."
    )
    parked_due.parked_until = reporting_date() - timedelta(days=1)
    db.flush()

    stale = make_deal(db, owner, unsynced_customer, value=Decimal("200.00"))
    _set_activity_days_ago(db, stale, 40)
    fresh = make_deal(db, owner, unsynced_customer, value=Decimal("300.00"))
    assert fresh.status == DealStatus.OPEN

    counts = _svc(db).get_notifications()
    assert counts.companies_unsynced == 1
    assert counts.future_pipeline_due == 2  # due nurture + due parked
    assert counts.upcoming == 1
    assert counts.stale_deals == 1
    assert counts.total == 5  # Dashboard.svg bell badge
    assert counts.total == (
        counts.companies_unsynced
        + counts.future_pipeline_due
        + counts.upcoming
        + counts.stale_deals
    )


def test_notifications_owner_filter(db):
    owner = make_person(db)
    other = make_person(db, first="Joy", last="Nduta")
    mine = _make_customer(db, name="Mine Co", owner=owner)
    _make_customer(db, name="Theirs Co", owner=other)

    stale_mine = make_deal(db, owner, mine, value=Decimal("100.00"))
    _set_activity_days_ago(db, stale_mine, 40)
    stale_theirs = make_deal(db, other, mine, value=Decimal("100.00"))
    _set_activity_days_ago(db, stale_theirs, 40)

    counts = _svc(db).get_notifications(owner.id)
    assert counts.companies_unsynced == 1
    assert counts.stale_deals == 1
    assert counts.total == 2


# Close-reason aggregation (#57, QA finding 05)


def test_close_reasons_empty_state(db):
    service = _svc(db)

    lines = service.get_dashboard().close_reasons
    assert [line.reason for line in lines] == list(DealLostReason)
    assert all(line.count == 0 and line.share == 0.0 for line in lines)


def test_close_reasons_aggregate_lost_deals(db):
    owner = make_person(db)
    customer = _make_customer(db)

    for note in ("No budget left.", "Budget cut again."):
        deal = make_deal(db, owner, customer, value=Decimal("1000.00"))
        _deal_svc(db, owner).close(
            deal.id,
            DealCloseRequest(result="lost", reason=DealLostReason.NO_BUDGET, note=note),
        )
    timing = make_deal(db, owner, customer, value=Decimal("1000.00"))
    _deal_svc(db, owner).close(
        timing.id,
        DealCloseRequest(
            result="lost", reason=DealLostReason.BAD_TIMING, note="Renewing next year."
        ),
    )
    # Won deals carry a won reason and never count toward the lost bars.
    won = make_deal(db, owner, customer, value=Decimal("1000.00"))
    _deal_svc(db, owner).close(won.id, DealCloseRequest(result="won", note="Signed."))

    service = _svc(db)
    lines = service.get_dashboard().close_reasons
    assert [line.reason for line in lines] == list(DealLostReason)
    by_reason = {line.reason: line for line in lines}
    assert by_reason[DealLostReason.NO_BUDGET].count == 2
    assert by_reason[DealLostReason.NO_BUDGET].share == pytest.approx(2 / 3, abs=1e-4)
    assert by_reason[DealLostReason.BAD_TIMING].count == 1
    assert by_reason[DealLostReason.BAD_TIMING].share == pytest.approx(1 / 3, abs=1e-4)
    assert sum(line.count for line in lines) == 3


def test_close_reasons_honour_owner_filter(db):
    owner = make_person(db)
    other = make_person(db, first="Joy", last="Nduta")
    customer = _make_customer(db)

    mine = make_deal(db, owner, customer, value=Decimal("1000.00"))
    _deal_svc(db, owner).close(
        mine.id,
        DealCloseRequest(
            result="lost", reason=DealLostReason.NO_DECISION, note="Went silent."
        ),
    )
    theirs = make_deal(db, other, customer, value=Decimal("1000.00"))
    _deal_svc(db, other).close(
        theirs.id,
        DealCloseRequest(
            result="lost", reason=DealLostReason.PRICE_TOO_HIGH, note="Too dear."
        ),
    )

    service = _svc(db)
    scoped_dashboard = service.get_dashboard(owner.id)
    lines = {line.reason: line for line in scoped_dashboard.close_reasons}
    assert lines[DealLostReason.NO_DECISION].count == 1
    assert lines[DealLostReason.NO_DECISION].share == 1.0
    assert lines[DealLostReason.PRICE_TOO_HIGH].count == 0


# Currency lens (#57, QA finding 06)


def test_dashboard_currency_lens_converts_reported_values(db):
    owner = make_person(db)
    customer = _make_customer(db)
    won = make_deal(db, owner, customer, value=Decimal("400.00"))
    _deal_svc(db, owner).close(won.id, DealCloseRequest(result="won", note="Signed."))
    make_deal(db, owner, customer, value=Decimal("1000.00"))

    def in_kes(usd_value: str) -> Decimal:
        return convert_from_usd(Decimal(usd_value), "KES")

    service = _svc(db)
    usd = service.get_dashboard()
    kes = service.get_dashboard(currency=Currency.KES)

    assert usd.currency == "USD"
    assert kes.currency == "KES"
    assert kes.kpis.total_arr_pipeline.value == in_kes("1000.00")
    assert kes.kpis.pipeline_weighted.value == in_kes("100.00")
    assert kes.kpis.won_this_period.value == in_kes("400.00")
    assert kes.bookings_12_months[-1].won_value == in_kes("400.00")

    by_stage = {line.stage: line for line in kes.pipeline_by_stage}
    assert by_stage[DealStage.ACTIVATION].value == in_kes("1000.00")

    # Counts and ratio fields are lens-invariant: only the money moves.
    assert kes.kpis.pipeline_weighted.open_deal_count == 1
    assert by_stage[DealStage.ACTIVATION].share == 1.0
    usd_quota = {line.user.id: line for line in usd.rep_quota}
    kes_quota = {line.user.id: line for line in kes.rep_quota}
    assert kes_quota[owner.id].percent == usd_quota[owner.id].percent
    assert kes_quota[owner.id].quota == convert_from_usd(
        usd_quota[owner.id].quota, "KES"
    )


def test_currency_lens_endpoints(client, db):
    owner = make_person(db)
    customer = _make_customer(db)
    make_deal(db, owner, customer, value=Decimal("1000.00"))
    lost = make_deal(db, owner, customer, value=Decimal("500.00"))
    _deal_svc(db, owner).close(
        lost.id,
        DealCloseRequest(
            result="lost", reason=DealLostReason.NO_BUDGET, note="No budget."
        ),
    )

    _install_actor(owner)
    try:
        dashboard = client.get(f"{API}/dashboard", params={"currency": "KES"})
        invalid = client.get(f"{API}/dashboard", params={"currency": "JPY"})
    finally:
        _clear_actor()

    assert dashboard.status_code == 200
    body = dashboard.json()
    assert body["currency"] == "KES"
    total_arr = Decimal(str(body["kpis"]["total_arr_pipeline"]["value"]))
    assert total_arr == convert_from_usd(Decimal("1000.00"), "KES")
    reasons = {line["reason"]: line["count"] for line in body["close_reasons"]}
    assert reasons[DealLostReason.NO_BUDGET.value] == 1

    assert invalid.status_code == 422


# Read-snapshot dependency


class _FakeDialect:
    name = "postgresql"


class _FakeBind:
    dialect = _FakeDialect()


class _FakeSession:
    def __init__(self) -> None:
        self.transaction_active = True
        self.commits = 0
        self.connection_options: list[dict] = []
        self.statements: list[str] = []

    def in_transaction(self) -> bool:
        return self.transaction_active

    def commit(self) -> None:
        self.commits += 1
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


def test_sales_desk_service_starts_postgres_repeatable_read_snapshot():
    db = _FakeSession()
    service = get_sales_desk_service(db, SimpleNamespace())

    assert service.db is db
    assert db.commits == 1
    assert db.connection_options == [{"isolation_level": "REPEATABLE READ"}]
    assert db.statements == ["SET TRANSACTION READ ONLY"]


# CSV exports (route level)


def _export_artifact(monkeypatch, tmp_path, name: str):
    artifact = tmp_path / name
    monkeypatch.setattr(sales_desk_router, "_temporary_csv_path", lambda: str(artifact))
    return artifact


def test_pipeline_export_csv_success(client, db, monkeypatch, tmp_path):
    artifact = _export_artifact(monkeypatch, tmp_path, "pipeline.csv")
    owner = make_person(db)
    customer = _make_customer(db)
    open_deal = make_deal(db, owner, customer, value=Decimal("11880.00"))
    closed = make_deal(db, owner, customer, value=Decimal("500.00"))
    _deal_svc(db, owner).close(
        closed.id,
        DealCloseRequest(
            result="lost", reason=DealLostReason.PRICE_TOO_HIGH, note="Too expensive."
        ),
    )

    _install_actor(owner)
    try:
        response = client.get(f"{API}/exports/pipeline", params={"tab": "open"})
    finally:
        _clear_actor()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert not artifact.exists()  # background cleanup ran

    rows = _parse_csv(response.text)
    assert rows[0] == PIPELINE_EXPORT_COLUMNS
    assert len(rows) == 2  # header + the single OPEN deal (filter honoured)
    data = dict(zip(PIPELINE_EXPORT_COLUMNS, rows[1], strict=True))
    assert data["Company"] == customer.company_name
    assert data["Contact"] == "Alice Wanjiru"
    assert data["Owner"] == "Tabitha Kimani"
    assert data["Deal"] == open_deal.deal_number
    assert data["Currency"] == "USD"
    assert data["Annual value"] == str(open_deal.value)
    assert data["Status"] == "open"
    assert data["Stage"] == "Activation"
    assert data["Probability %"] == "10"
    assert data["Weighted value"] == "1188.00"
    assert data["Expected close"] == open_deal.expected_close.isoformat()
    assert data["Lost reason"] == ""
    assert data["Last activity"] == reporting_date().isoformat()

    event = db.query(AuditEvent).filter(AuditEvent.action == "sales_desk_export").one()
    assert event.after["success"] is True
    assert event.after["export_type"] == "pipeline"
    assert event.after["filters"] == {"tab": "open"}
    assert event.after["export_metrics"] == {"exported_data_row_count": 1}


def test_pipeline_export_escapes_csv_and_formula_injection(
    client, db, monkeypatch, tmp_path
):
    _export_artifact(monkeypatch, tmp_path, "escaped.csv")
    owner = make_person(db)
    customer = _make_customer(db, name='=HYPERLINK("http://evil.example")')
    make_deal(db, owner, customer, name='The "big" one, for now')

    _install_actor(owner)
    try:
        response = client.get(f"{API}/exports/pipeline")
    finally:
        _clear_actor()

    rows = _parse_csv(response.text)
    data = dict(zip(PIPELINE_EXPORT_COLUMNS, rows[1], strict=True))
    # Formula neutralised with a leading apostrophe; structure fully intact.
    assert data["Company"] == '\'=HYPERLINK("http://evil.example")'
    assert data["Name"] == 'The "big" one, for now'


def test_pipeline_export_preflight_row_limit(client, db, monkeypatch, tmp_path):
    artifact = _export_artifact(monkeypatch, tmp_path, "limited.csv")
    monkeypatch.setattr(settings, "REPORT_EXPORT_MAX_ROWS", 1)
    owner = make_person(db)
    customer = _make_customer(db)
    make_deal(db, owner, customer, value=Decimal("100.00"))
    make_deal(db, owner, customer, value=Decimal("200.00"))

    _install_actor(owner)
    try:
        response = client.get(f"{API}/exports/pipeline")
    finally:
        _clear_actor()

    assert response.status_code == 400
    assert "more than 1 rows" in response.text
    assert not artifact.exists()  # cleaned up on the failure path

    event = db.query(AuditEvent).filter(AuditEvent.action == "sales_desk_export").one()
    assert event.after["success"] is False
    assert event.after["failure"] == "BadRequestException"


def test_export_audit_failure_blocks_response_and_removes_file(
    client, db, monkeypatch, tmp_path
):
    artifact = _export_artifact(monkeypatch, tmp_path, "audit-failed.csv")

    def fail_audit(*args, **kwargs):
        raise OSError("audit down")

    monkeypatch.setattr(sales_desk_audit, "_append_audit", fail_audit)
    owner = make_person(db)
    customer = _make_customer(db)
    make_deal(db, owner, customer, value=Decimal("100.00"))

    _install_actor(owner)
    try:
        with pytest.raises(OSError, match="audit down"):
            client.get(f"{API}/exports/pipeline")
    finally:
        _clear_actor()

    assert not artifact.exists()
    # Fail-closed: nothing half-written survives in the audit trail.
    assert (
        db.query(AuditEvent).filter(AuditEvent.action == "sales_desk_export").count()
        == 0
    )


def test_dashboard_export_csv(client, db, monkeypatch, tmp_path):
    artifact = _export_artifact(monkeypatch, tmp_path, "dashboard.csv")
    owner = make_person(db)
    customer = _make_customer(db)
    make_deal(db, owner, customer, value=Decimal("2700.00"))

    _install_actor(owner)
    try:
        response = client.get(f"{API}/exports/dashboard")
    finally:
        _clear_actor()

    assert response.status_code == 200
    assert not artifact.exists()

    rows = _parse_csv(response.text)
    sections = [row[0] for row in rows if row]
    assert "KPIs" in sections
    assert "Bookings — 12 months" in sections
    assert "Active pipeline by stage" in sections
    assert "Rep pipeline vs. quota" in sections
    assert "Recently added companies" in sections
    kpi_row = next(row for row in rows if row and row[0] == "Pipeline (weighted)")
    assert kpi_row[1] == "270.00"
    assert kpi_row[2] == "1"

    event = db.query(AuditEvent).filter(AuditEvent.action == "sales_desk_export").one()
    assert event.after["success"] is True
    assert event.after["export_type"] == "dashboard"
    assert event.after["export_metrics"] == {"exported_data_row_count": len(rows)}


# Endpoint smoke (routing + response models)


def test_dashboard_and_notifications_endpoints(client, db):
    owner = make_person(db)
    customer = _make_customer(db)
    make_deal(db, owner, customer, value=Decimal("2700.00"))

    _install_actor(owner)
    try:
        dashboard = client.get(f"{API}/dashboard")
        filtered = client.get(f"{API}/dashboard", params={"owner": str(owner.id)})
        notifications = client.get(f"{API}/notifications")
    finally:
        _clear_actor()

    assert dashboard.status_code == 200
    body = dashboard.json()
    assert body["currency"] == "USD"
    weighted = body["kpis"]["pipeline_weighted"]
    assert Decimal(str(weighted["value"])) == Decimal("270.00")
    assert body["kpis"]["pipeline_weighted"]["open_deal_count"] == 1
    assert len(body["bookings_12_months"]) == 12
    assert filtered.status_code == 200

    assert notifications.status_code == 200
    counts = notifications.json()
    assert counts["total"] == (
        counts["companies_unsynced"]
        + counts["future_pipeline_due"]
        + counts["upcoming"]
        + counts["stale_deals"]
    )


def test_reps_are_this_organisations_members(client, db):
    ann = make_person(db, "Ann", "Achieng")
    beta = create_organisation(db, "Beta", "beta")
    join(db, ann, beta)
    db.query(OrganisationMembership).filter(
        OrganisationMembership.user_id == ann.id
    ).delete()
    ben = make_person(db, "Ben", "Baraka")
    db.flush()

    people = {person["id"]: person for person in client.get(f"{API}/reps").json()}

    assert str(ann.id) not in people
    assert people[str(ben.id)] == {
        "id": str(ben.id),
        "name": "Ben Baraka",
        "initials": "BB",
    }
