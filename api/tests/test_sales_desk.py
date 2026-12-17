"""The Sales Desk dashboard, notification counts, reps and CSV exports."""

import csv
import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.modules.sales_desk.audit as sales_desk_audit
import app.modules.sales_desk.router as sales_desk_router
from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.dependencies import get_current_user, get_sales_desk_service
from app.common.report_periods import add_months
from app.common.reporting_time import reporting_date, reporting_timezone
from app.constants.enums import (
    DashboardPeriod,
    DealLostReason,
    DealStage,
    DealStatus,
    UserRole,
)
from app.lib.config import settings
from app.main import app
from app.modules.deals.schemas import (
    DealActivityCreate,
    DealCloseRequest,
    FollowUp,
)
from app.modules.deals.service import DealService
from app.modules.members.models import OrganisationMembership
from app.modules.nurture.models import PlannedDeal
from app.modules.nurture.schemas import PlannedDealInput
from app.modules.nurture.service import NurtureService
from app.modules.sales_desk.service import (
    PIPELINE_EXPORT_COLUMNS,
    SalesDeskService,
    period_window,
)
from tests.conftest import auth_headers, create_organisation
from tests.desk import (
    company_of,
    join,
    make_customer,
    make_deal,
    make_person,
    save_settings,
)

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

D = Decimal


def _won_on(db, owner, company, day, value, currency="USD", result="won"):
    """A deal closed on ``day``."""
    deal = make_deal(db, owner, company, value=D(value), currency=currency)
    _deal_svc(db, owner).close(
        deal.id,
        DealCloseRequest(
            result=result, reason=None if result == "won" else DealLostReason.NO_BUDGET
        ),
    )
    deal.closed_at = datetime.combine(day, time(12), tzinfo=reporting_timezone())
    db.flush()
    return deal


def test_dashboard_empty_state(db):
    seen = _svc(db).get_dashboard(currency="KES")
    assert (seen.currency, seen.pipeline.deal_count) == ("KES", 0)
    assert seen.pipeline.weighted_value == seen.won.value == D("0.00")
    assert seen.win_rate is None
    assert len(seen.bookings) == 12
    assert [line.deal_count for line in seen.stages] == [0, 0, 0, 0]
    assert seen.follow_ups == seen.recent_updates == seen.reps == []
    assert seen.lost_by_reason == []


def test_the_pipeline_is_the_pipeline_pages(db):
    """The design's figures: 46,530 weighted of 72,180."""
    owner = make_person(db)
    customer = _make_customer(db)
    for stage, value in zip(
        DealStage, ("2700.00", "5760.00", "11880.00", "51840.00"), strict=True
    ):
        make_deal(db, owner, customer, value=D(value), stage=stage)
    parked = make_deal(db, owner, customer, value=D("9000.00"))
    _deal_svc(db, owner).park(
        parked.id, reporting_date() + timedelta(days=30), "Budget frozen."
    )

    seen = _svc(db).get_dashboard(currency="USD")
    assert seen.pipeline.model_dump() == {
        "deal_count": 4,
        "value": D("72180.00"),
        "weighted_value": D("46530.00"),
    }
    assert [(line.deal_count, line.value) for line in seen.stages][-1] == (
        1,
        D("51840.00"),
    )
    (rep,) = seen.reps
    assert rep.open == seen.pipeline


def test_currencies_are_never_added_up(db):
    owner = make_person(db)
    company = company_of(db, _make_customer(db))
    make_deal(db, owner, company, value=D("1000.00"))
    make_deal(db, owner, company, value=D("500000.00"), currency="KES")
    _won_on(db, owner, company, reporting_date(), "70.00")
    _won_on(db, owner, company, reporting_date(), "9000.00", "KES")

    dollars = _svc(db).get_dashboard(currency="USD")
    assert (dollars.pipeline.value, dollars.won.value) == (D("1000.00"), D("70.00"))
    assert dollars.other_currencies == {"KES": 1}
    shillings = _svc(db).get_dashboard(currency="KES")
    assert (shillings.pipeline.value, shillings.won.value) == (
        D("500000.00"),
        D("9000.00"),
    )
    assert sum(month.won for month in shillings.bookings) == D("9000.00")


@pytest.mark.no_db
def test_period_windows():
    today = date(2026, 5, 10)
    windows = {p.value: period_window(p, today) for p in DashboardPeriod}
    assert windows["month"] == (date(2026, 5, 1), date(2026, 6, 1), 1)
    assert windows["last_12_months"] == (date(2025, 5, 11), date(2026, 5, 11), 12)
    start, end, months = windows["quarter"]
    assert (months, add_months(start, 3)) == (3, end)
    assert start <= today < end
    start, end, months = windows["year"]
    assert (months, add_months(start, 12)) == (12, end)


def test_results_of_the_period_win_rate_and_reasons(db):
    owner = make_person(db)
    company = company_of(db, _make_customer(db))
    today = reporting_date()
    month = today.replace(day=1)
    _won_on(db, owner, company, month, "100.00")
    _won_on(db, owner, company, month, "50.00")
    _won_on(db, owner, company, month, "30.00", result="lost")
    _won_on(db, owner, company, month - timedelta(days=1), "999.00")
    _won_on(db, owner, company, add_months(month, -12), "5.00")

    seen = _svc(db).get_dashboard(currency="USD", period=DashboardPeriod.MONTH)
    assert (seen.won.deal_count, seen.won.value) == (2, D("150.00"))
    assert (seen.lost.deal_count, seen.lost.value, seen.win_rate) == (1, D("30.00"), 67)
    (reason,) = seen.lost_by_reason
    assert (reason.reason, reason.value) == (DealLostReason.NO_BUDGET, D("30.00"))
    last = seen.bookings[-1]
    assert (last.month, last.won, last.lost) == (month, D("150.00"), D("30.00"))
    assert seen.bookings[-2].won == D("999.00")
    assert seen.bookings[0].month == add_months(month, -11)
    assert sum(line.won for line in seen.bookings) == D("1149.00")


def test_quotas_are_yearly_per_currency_and_shared_out(db):
    ann, ben = make_person(db, "Ann", "A"), make_person(db, "Ben", "B")
    company = company_of(db, _make_customer(db))
    save_settings(
        db,
        "sales_desk",
        defaultRepQuota={"USD": "1200"},
        repQuotas={str(ann.id): {"KES": "2400", "USD": "0"}},
    )
    today = reporting_date()
    _won_on(db, ann, company, today, "150.00", "KES")
    _won_on(db, ben, company, today, "150.00")

    def lines(currency, period):
        seen = _svc(db).get_dashboard(currency=currency, period=period)
        return {
            line.rep.name: (line.won.value, line.quota, line.attainment)
            for line in seen.reps
        }

    assert lines("USD", DashboardPeriod.MONTH) == {
        "Ann A": (D("0.00"), D("0.00"), None),
        "Ben B": (D("150.00"), D("100.00"), 150),
    }
    assert lines("KES", DashboardPeriod.QUARTER) == {
        "Ann A": (D("150.00"), D("600.00"), 25),
        "Ben B": (D("0.00"), None, None),
    }


def test_follow_ups_updates_and_activity(db):
    owner = make_person(db)
    company = company_of(db, _make_customer(db))
    service = _deal_svc(db, owner)
    today = reporting_date()
    for days in (14, 0, 15):
        deal = make_deal(db, owner, company, name=f"In {days}")
        service.plan_follow_up(
            deal.id, FollowUp(date=today + timedelta(days=days), type="call")
        )
    late = make_deal(db, owner, company, name="Late")
    service.plan_follow_up(late.id, FollowUp(date=today, type="call"))
    late.follow_up_on = today - timedelta(days=3)
    service.log_activity(late.id, DealActivityCreate(type="call", note="Rang Asha"))
    service.log_activity(
        late.id,
        DealActivityCreate(
            type="call", note="Long ago", activity_date=today - timedelta(days=30)
        ),
    )

    seen = _svc(db).get_dashboard(currency="USD")
    assert [deal.name for deal in seen.follow_ups] == ["Late", "In 0", "In 14"]
    assert len(seen.recent_updates) == 6
    latest = seen.recent_updates[0]
    assert (latest.note, latest.deal_name) == ("Rang Asha", "Late")
    # Four "Opportunity created" notes; a call 30 days ago is out of the window.
    assert seen.activity.model_dump() == {
        "call": 1,
        "email": 0,
        "meeting": 0,
        "note": 4,
    }


def test_a_company_has_the_history_of_all_its_deals(client, db):
    owner = make_person(db)
    one = company_of(db, _make_customer(db, "One"))
    two = company_of(db, _make_customer(db, "Two"))
    dollars = make_deal(db, owner, one, name="Dollars")
    make_deal(db, owner, one, name="Shillings", currency="KES")
    make_deal(db, owner, two, name="Someone else's")
    _deal_svc(db, owner).log_activity(
        dollars.id,
        DealActivityCreate(
            type="call",
            note="Rang Asha",
            activity_date=reporting_date() - timedelta(days=2),
        ),
    )
    db.commit()

    def seen(company, **params):
        response = client.get(
            f"{API}/activities",
            params={"companyId": str(company.id), "withTotal": True, **params},
            headers=auth_headers(owner),
        )
        assert response.status_code == 200, response.text
        return response.json()

    history = seen(one)
    assert history["metadata"]["total"] == 3
    assert {row["deal_name"] for row in history["items"]} == {"Dollars", "Shillings"}
    last = history["items"][-1]
    assert (last["note"], last["author"]["name"]) == ("Rang Asha", "Tabitha Kimani")
    assert seen(one, page=2, per_page=2)["items"] == [last]
    assert [row["deal_name"] for row in seen(two)["items"]] == ["Someone else's"]


def test_rep_and_company_filters(db):
    ann, ben = make_person(db, "Ann", "A"), make_person(db, "Ben", "B")
    one = company_of(db, _make_customer(db, "One"))
    two = company_of(db, _make_customer(db, "Two"))
    make_deal(db, ann, one, value=D("10.00"))
    make_deal(db, ben, one, value=D("20.00"))
    make_deal(db, ben, two, value=D("40.00"))
    make_deal(db, ben, two, value=D("80.00"), currency="KES")

    mine = _svc(db).get_dashboard(currency="USD", owner_id=ann.id)
    assert mine.pipeline.value == D("10.00")
    assert [line.rep.name for line in mine.reps] == ["Ann A"]
    assert mine.other_currencies == {}
    theirs = _svc(db).get_dashboard(currency="USD", company_id=two.id)
    assert theirs.pipeline.value == D("40.00")
    assert theirs.other_currencies == {"KES": 1}
    assert len(theirs.recent_updates) == 1


def test_another_organisation_has_its_own_dashboard(db):
    owner = make_person(db)
    make_deal(db, owner, _make_customer(db))
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        seen = _svc(db).get_dashboard(currency="USD")
        assert (seen.pipeline.deal_count, seen.reps, seen.recent_updates) == (0, [], [])
        assert _svc(db).get_notifications().total == 0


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

    for title, days in (("Due", 0), ("Upcoming", 7), ("Later", 15)):
        NurtureService(db, current_user=owner).create(
            PlannedDealInput(
                company_id=company_of(db, synced_customer).id,
                title=title,
                owner_id=owner.id,
                engage_on=reporting_date() + timedelta(days=days),
            )
        )

    parked_due = make_deal(db, owner, unsynced_customer, value=Decimal("100.00"))
    _deal_svc(db, owner).park(
        parked_due.id, reporting_date() + timedelta(days=30), "Wait for budget."
    )
    db.query(PlannedDeal).filter_by(deal_id=parked_due.id).one().engage_on = (
        reporting_date() - timedelta(days=1)
    )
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
        response = client.get(
            f"{API}/exports/dashboard", params={"currency": "USD", "period": "year"}
        )
    finally:
        _clear_actor()

    assert response.status_code == 200
    assert not artifact.exists()

    rows = _parse_csv(response.text)
    by_name = {row[0]: row[1:] for row in rows if row}
    assert by_name["Currency"] == ["USD"]
    assert by_name["Pipeline"] == ["2700.00", "1"]
    assert by_name["Pipeline (weighted)"] == ["270.00", ""]
    assert by_name["Activation"] == ["2700.00", "1", "270.00"]
    assert by_name["Tabitha Kimani"][:2] == ["1", "270.00"]
    assert {"Bookings, last 12 months", "Sales reps", "Lost by reason"} <= set(by_name)

    event = db.query(AuditEvent).filter(AuditEvent.action == "sales_desk_export").one()
    assert event.after["success"] is True
    assert event.after["export_type"] == "dashboard"
    assert event.after["filters"] == {"currency": "USD", "period": "year"}
    assert event.after["export_metrics"] == {"exported_data_row_count": len(rows)}


# Endpoint smoke (routing + response models)


def test_dashboard_and_notifications_endpoints(client, db):
    owner = make_person(db)
    make_deal(db, owner, _make_customer(db), value=Decimal("2700.00"))

    _install_actor(owner)
    try:
        dollars = client.get(f"{API}/dashboard", params={"currency": "USD"})
        default = client.get(f"{API}/dashboard")
        nobody = client.get(
            f"{API}/dashboard", params={"currency": "USD", "ownerId": str(uuid4())}
        )
        unknown = client.get(f"{API}/dashboard", params={"currency": "JPY"})
        notifications = client.get(f"{API}/notifications")
    finally:
        _clear_actor()

    assert dollars.status_code == 200
    assert Decimal(dollars.json()["pipeline"]["weighted_value"]) == Decimal("270.00")
    assert dollars.json()["period"] == "quarter"
    # The organisation reports in shillings.
    assert default.json()["currency"] == "KES"
    assert default.json()["other_currencies"] == {"USD": 1}
    assert nobody.json()["pipeline"]["deal_count"] == 0
    assert unknown.status_code == 422
    counts = notifications.json()
    assert counts.pop("total") == sum(counts.values())


def test_reps_are_this_organisations_members(client, db):
    ann = make_person(db, "Ann", "Achieng")
    beta = create_organisation(db, "Beta", "beta")
    join(db, ann, beta)
    db.query(OrganisationMembership).filter(
        OrganisationMembership.user_id == ann.id
    ).delete()
    ben = make_person(db, "Ben", "Baraka")
    db.flush()

    assert client.get(f"{API}/reps").status_code == 401
    reply = client.get(f"{API}/reps", headers=auth_headers(ben))
    assert reply.status_code == 200
    people = {person["id"]: person for person in reply.json()}

    assert str(ann.id) not in people
    assert people[str(ben.id)] == {
        "id": str(ben.id),
        "name": "Ben Baraka",
        "initials": "BB",
    }
