"""The future pipeline: planned deals, parked deals, moving and isolation."""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.dependencies import get_current_user, token_organisation_id
from app.common.exceptions import (
    BadRequestException,
    ForbiddenException,
    NotFoundException,
)
from app.common.pagination import PaginationParams
from app.common.reporting_time import reporting_date
from app.constants.enums import (
    DealStage,
    DealStatus,
    ModuleKey,
    PlannedDealType,
    UserRole,
)
from app.main import app
from app.modules.deals.models import Deal
from app.modules.deals.schemas import DealUpdate
from app.modules.deals.service import DealService
from app.modules.nurture.models import PlannedDeal
from app.modules.nurture.schemas import PlannedDealInput
from app.modules.nurture.service import NurtureService, due_state
from app.modules.owner.models import OwnerModuleSetting
from tests.conftest import FIRST_ORGANISATION_ID, create_organisation
from tests.desk import make_company, make_deal, make_person

API = "/api/v1/nurture"


@pytest.fixture
def rep(db):
    person = make_person(db)
    identity = SimpleNamespace(id=person.id, role=UserRole.MEMBER)
    app.dependency_overrides[get_current_user] = lambda: identity
    app.dependency_overrides[token_organisation_id] = lambda: FIRST_ORGANISATION_ID
    yield person
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(token_organisation_id, None)


@pytest.fixture
def future(db, rep):
    return NurtureService(db, current_user=rep)


def _in(days: int) -> date:
    return reporting_date() + timedelta(days=days)


def _input(company, rep, **values) -> PlannedDealInput:
    return PlannedDealInput(
        **{
            "company_id": company.id,
            "title": "Intune device management",
            "owner_id": rep.id,
            "engage_on": _in(30),
            "est_value": Decimal("4200.00"),
            "why": "Budget opens in July",
            **values,
        }
    )


def _list(future, **filters):
    page = future.list_planned(PaginationParams(page=1, per_page=20), **filters)
    return [item.title for item in page.items]


@pytest.mark.no_db
def test_due_states():
    today = date(2026, 5, 10)
    states = [
        due_state(today + timedelta(days=n), today).model_dump() for n in (-2, 0, 45)
    ]
    assert states == [
        {"state": "overdue", "days": -2, "label": "Overdue"},
        {"state": "today", "days": 0, "label": "Today"},
        {"state": "in_days", "days": 45, "label": "45d"},
    ]


def test_a_planned_deal_is_in_its_companys_currency(db, rep, future):
    company = make_company(db, currency="KES")
    planned = future.create(_input(company, rep, next_step=" Call Asha "))
    seen = future.build_response(planned)
    assert (seen.currency, seen.type) == ("KES", PlannedDealType.NURTURE)
    assert (seen.next_step, seen.is_moved, seen.deal) == ("Call Asha", False, None)

    dollars = make_company(db, "Acacia", currency="USD")
    future.update(planned.id, _input(dollars, rep), planned.version)
    seen = future.build_response(planned)
    assert (seen.company.name, seen.currency, seen.version) == ("Acacia", "USD", 2)


def test_moving_opens_a_deal_once(db, rep, future):
    company = make_company(db, currency="KES")
    planned = future.create(_input(company, rep))
    deal = future.move(planned.id)

    assert (deal.name, deal.value, deal.currency) == (
        "Intune device management",
        Decimal("4200.00"),
        "KES",
    )
    assert (deal.stage, deal.owner_id) == (DealStage.ACTIVATION, rep.id)
    assert deal.expected_close == _in(60)
    assert [a.note for a in deal.activities] == [
        "Moved from future pipeline — Budget opens in July"
    ]
    seen = future.build_response(planned)
    assert seen.is_moved
    assert seen.deal.id == deal.id
    for again in (
        lambda: future.move(planned.id),
        lambda: future.delete(planned.id),
        lambda: future.update(planned.id, _input(company, rep), planned.version),
    ):
        with pytest.raises(BadRequestException, match="in the pipeline already"):
            again()
    assert db.query(Deal).count() == 1


def test_a_moved_one_waits_again_when_its_deal_is_deleted(db, rep, future):
    planned = future.create(_input(make_company(db), rep))
    deal = future.move(planned.id)
    DealService(db, current_user=rep).delete(deal.id)
    assert (planned.deal_id, planned.moved_at) == (None, None)
    assert _list(future) == ["Intune device management"]


def test_moving_needs_an_owner_and_a_currency_that_is_on(db, rep, future):
    planned = future.create(_input(make_company(db, currency="USD"), rep))
    planned.owner_id = None
    db.flush()
    with pytest.raises(BadRequestException, match="who owns it"):
        future.move(planned.id)
    planned.owner_id = rep.id
    planned.currency = "EUR"
    db.flush()
    with pytest.raises(BadRequestException):
        future.move(planned.id)
    assert planned.moved_at is None


# Parked deals


def test_a_parked_deal_waits_here_and_comes_back_as_itself(db, rep, future):
    deals = DealService(db, current_user=rep)
    deal = make_deal(db, rep, make_company(db), stage=DealStage.NEGOTIATION)
    deals.park(deal.id, _in(20), "Budget frozen")
    planned = db.query(PlannedDeal).one()
    seen = future.build_response(planned)
    assert (seen.type, seen.why, seen.engage_on) == (
        PlannedDealType.PARKED,
        "Budget frozen",
        _in(20),
    )
    assert (seen.title, seen.est_value) == (deal.name, deal.value)
    assert (seen.is_moved, seen.deal.id) == (False, deal.id)

    assert future.move(planned.id).id == deal.id
    assert (deal.status, deal.stage) == (DealStatus.OPEN, DealStage.NEGOTIATION)
    assert planned.moved_at is not None

    deals.park(deal.id, _in(40), "Frozen again")
    assert db.query(PlannedDeal).one().why == "Frozen again"
    assert planned.moved_at is None
    deals.resume(deal.id)
    assert planned.moved_at is not None


def test_a_parked_deal_and_its_planned_deal_stay_alike(db, rep, future):
    deals = DealService(db, current_user=rep)
    company = make_company(db)
    deal = make_deal(db, rep, company)
    deals.park(deal.id, _in(20), "Budget frozen")
    planned = db.query(PlannedDeal).one()

    change = _input(
        company,
        rep,
        type="parked",
        title="Renamed",
        est_value=Decimal("99.00"),
        engage_on=_in(50),
    )
    future.update(planned.id, change, planned.version)
    assert (deal.name, deal.value, deal.parked_until) == (
        "Renamed",
        Decimal("99.00"),
        _in(50),
    )
    deals.update(deal.id, DealUpdate(value=Decimal("120.00")), deal.version)
    assert (planned.est_value, planned.why) == (
        Decimal("120.00"),
        "Budget opens in July",
    )

    with pytest.raises(BadRequestException, match="type and company stay"):
        future.update(planned.id, _input(company, rep), planned.version)
    with pytest.raises(BadRequestException, match="keeps a value"):
        future.update(
            planned.id,
            _input(company, rep, type="parked", est_value=None),
            planned.version,
        )
    with pytest.raises(BadRequestException, match="parked deal"):
        future.delete(planned.id)
    deals.delete(deal.id)
    assert db.query(PlannedDeal).count() == 0


# Lists


def test_tabs_order_search_and_summary(db, rep, future):
    tours = make_company(db, "Savanna Tours", currency="USD")
    shop = make_company(db, "Duka", currency="KES")
    future.create(_input(tours, rep, title="Later", engage_on=_in(15), why=None))
    future.create(_input(shop, rep, title="Soon", engage_on=_in(14), type="parked"))
    future.create(_input(tours, rep, title="Past", engage_on=_in(-3), est_value=None))
    moved = future.create(_input(shop, rep, title="Gone", engage_on=_in(-9)))
    future.move(moved.id)

    assert _list(future) == ["Past", "Soon", "Later"]
    assert _list(future, tab="parked") == ["Soon"]
    assert _list(future, tab="nurture") == ["Past", "Later"]
    assert _list(future, tab="moved") == ["Gone"]
    assert _list(future, search="duka") == ["Soon"]
    assert _list(future, search="JULY") == ["Past", "Soon"]
    assert _list(future, company_id=tours.id) == ["Past", "Later"]
    assert _list(future, owner_id=uuid4()) == []

    summary = future.summary()
    assert summary.model_dump(exclude={"values"}) == {
        "all": 3,
        "parked": 1,
        "nurture": 2,
        "moved": 1,
        "due": 1,
        "due_soon": 2,
    }
    assert [(v.currency, v.count, v.est_value) for v in summary.values] == [
        ("KES", 1, Decimal("4200.00")),
        ("USD", 2, Decimal("4200.00")),
    ]


# The API


def test_the_whole_run_over_http(db, client, rep):
    company = make_company(db)
    body = {
        "companyId": str(company.id),
        "title": "Teams Phone",
        "ownerId": str(rep.id),
        "engageOn": _in(10).isoformat(),
    }
    created = client.post(API, json=body)
    assert created.status_code == 201, created.text
    url = f"{API}/{created.json()['id']}"
    assert created.json()["est_value"] is None
    changed = client.put(
        url, params={"expectedVersion": 1}, json={**body, "nextStep": "Call"}
    )
    assert changed.json()["next_step"] == "Call"
    assert client.put(url, params={"expectedVersion": 1}, json=body).status_code == 409
    for missing in ("companyId", "title", "ownerId", "engageOn"):
        partial = {key: value for key, value in body.items() if key != missing}
        assert client.post(API, json=partial).status_code == 422
    for unknown in ("companyId", "ownerId"):
        wrong = {**body, unknown: str(uuid4())}
        assert client.post(API, json=wrong).status_code == 404

    moved = client.post(f"{url}/move")
    assert moved.status_code == 201
    assert moved.json()["name"] == "Teams Phone"
    assert client.post(f"{url}/move").status_code == 400
    assert client.get(url).json()["deal"]["id"] == moved.json()["id"]
    other = client.post(API, json=body).json()
    assert client.delete(f"{API}/{other['id']}").status_code == 204
    assert client.get(f"{API}/summary").json()["moved"] == 1
    actions = {
        row.action
        for row in db.query(AuditEvent).filter(AuditEvent.entity_type == "planned_deal")
    }
    assert actions == {"created", "updated", "moved", "hard_deleted"}


def test_modules_are_checked(db, client, rep, future):
    planned = future.create(_input(make_company(db), rep))

    def switch_off(module):
        db.add(
            OwnerModuleSetting(
                owner_profile_id=FIRST_ORGANISATION_ID,
                module_key=module.value,
                enabled=False,
            )
        )
        db.flush()

    switch_off(ModuleKey.DEALS)
    with pytest.raises(ForbiddenException):
        future.move(planned.id)
    assert client.get(API).status_code == 200
    switch_off(ModuleKey.NURTURE)
    assert client.get(API).status_code == 403


def test_another_organisation_cannot_reach_it(db, rep, future):
    planned_id = future.create(_input(make_company(db), rep)).id
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        db.expire_all()
        theirs = make_company(db, "Theirs")
        for reach in (
            lambda: future.get_by_id(planned_id),
            lambda: future.move(planned_id),
            lambda: future.delete(planned_id),
        ):
            with pytest.raises(NotFoundException):
                reach()
        assert future.summary().all == 0
        data = {"id": theirs.id}
    db.expire_all()
    with pytest.raises(NotFoundException):
        future.create(_input(SimpleNamespace(**data), rep))
