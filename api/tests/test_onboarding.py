"""Sales Desk onboardings: starting, tasks, completing, filters and isolation."""

from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.dependencies import get_current_user, token_organisation_id
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.reporting_time import reporting_date
from app.constants.enums import ModuleKey, OnboardingStatus, UserRole
from app.main import app
from app.modules.companies.service import CompanyService
from app.modules.deals.schemas import DealCloseRequest
from app.modules.deals.service import DealService
from app.modules.onboarding.models import Onboarding
from app.modules.onboarding.schemas import (
    OnboardingStart,
    OnboardingTaskUpdate,
    OnboardingUpdate,
)
from app.modules.onboarding.service import OnboardingService
from app.modules.owner.models import OwnerModuleSetting
from tests.conftest import FIRST_ORGANISATION_ID, create_organisation
from tests.desk import make_company, make_deal, make_person, save_settings

API = "/api/v1/onboardings"

#: The prototype's checklist.
TASKS = [
    "Kick-off call held",
    "Admin access (GDAP) granted",
    "Domain verified",
    "Licences assigned",
    "Mailboxes migrated",
    "Security baseline applied",
    "Users trained",
    "Handover signed off",
]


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
def desk(db, rep):
    return OnboardingService(db, current_user=rep)


def _win(db, rep, deal):
    DealService(db, current_user=rep).close(deal.id, DealCloseRequest(result="won"))


def _of(db, company):
    return (
        db.query(Onboarding)
        .filter(Onboarding.company_id == company.id)
        .order_by(Onboarding.created_at)
        .all()
    )


def _start(desk, company, rep, **values):
    return desk.start(OnboardingStart(company_id=company.id, owner_id=rep.id, **values))


def _tick_all(desk, onboarding):
    for task in list(onboarding.tasks):
        desk.update_task(onboarding.id, task.id, OnboardingTaskUpdate(done=True))


# Starting


def test_a_win_starts_the_standard_checklist(db, rep, desk):
    company = make_company(db)
    deal = make_deal(db, rep, company)
    _win(db, rep, deal)

    (onboarding,) = _of(db, company)
    seen = desk.build_response(onboarding)
    today = reporting_date()
    assert [task.label for task in seen.tasks] == TASKS
    assert (seen.owner.id, seen.deal.id) == (rep.id, deal.id)
    assert (seen.start_on, seen.target_on) == (today, today + timedelta(days=30))
    assert seen.status == OnboardingStatus.NOT_STARTED
    assert not seen.can_complete
    assert company_status(db, company) == "onboarding"


def company_status(db, company):
    return CompanyService(db).build_responses([company])[0].status


def test_a_company_has_one_active_onboarding(db, rep, desk):
    company = make_company(db)
    _win(db, rep, make_deal(db, rep, company))
    _win(db, rep, make_deal(db, rep, company, name="More seats"))
    (first,) = _of(db, company)
    with pytest.raises(BadRequestException, match="under way"):
        _start(desk, company, rep)

    _tick_all(desk, first)
    desk.complete(first.id)
    second = _start(desk, company, rep)
    assert second.id != first.id
    with pytest.raises(BadRequestException, match="under way"):
        desk.reopen(first.id)


def test_winning_a_reopened_deal_starts_one_only_if_none_is_active(db, rep, desk):
    company = make_company(db)
    deal = make_deal(db, rep, company)
    deals = DealService(db, current_user=rep)
    _win(db, rep, deal)
    deals.reopen(deal.id)
    _win(db, rep, deal)
    (first,) = _of(db, company)

    _tick_all(desk, first)
    desk.complete(first.id)
    deals.reopen(deal.id)
    _win(db, rep, deal)
    assert len(_of(db, company)) == 2


def test_a_manual_start_links_the_latest_won_deal(db, rep, desk):
    company = make_company(db)
    assert _start(desk, company, rep).deal_id is None

    other = make_company(db, "Acacia")
    deal = make_deal(db, rep, other)
    _win(db, rep, deal)
    (first,) = _of(db, other)
    _tick_all(desk, first)
    desk.complete(first.id)
    start = reporting_date() + timedelta(days=5)
    second = _start(desk, other, rep, start_on=start)
    assert second.deal_id == deal.id
    assert second.target_on == start + timedelta(days=30)


def test_the_go_live_is_not_before_the_start(db, rep, desk):
    today = reporting_date()
    company = make_company(db)
    with pytest.raises(BadRequestException, match="on or after the start"):
        _start(desk, company, rep, target_on=today - timedelta(days=1))
    onboarding = _start(desk, company, rep)
    for change in ({"target_on": today - timedelta(days=1)}, {"target_on": None}):
        with pytest.raises(BadRequestException):
            desk.update(onboarding.id, OnboardingUpdate(**change), onboarding.version)


def test_the_checklist_is_copied_from_the_settings(db, rep, desk):
    first = _start(desk, make_company(db), rep)
    save_settings(db, "sales_desk", onboardingTasks=["Call them", "Send the bill"])
    second = _start(desk, make_company(db, "Acacia"), rep)
    assert [task.label for task in first.tasks] == TASKS
    assert [task.label for task in second.tasks] == ["Call them", "Send the bill"]
    assert second.template_version == first.template_version + 1


# Tasks


def test_status_follows_the_tasks(db, rep, desk):
    onboarding = _start(desk, make_company(db), rep)
    first, second, *_ = onboarding.tasks

    def change(task, **values):
        desk.update_task(onboarding.id, task.id, OnboardingTaskUpdate(**values))
        return desk.build_response(onboarding)

    seen = change(first, waiting=True, note=" They are on leave ")
    assert (seen.status, seen.tasks_waiting) == (OnboardingStatus.WAITING, 1)
    assert seen.tasks[0].note == "They are on leave"
    seen = change(first, done=True)
    assert (seen.status, seen.tasks_waiting) == (OnboardingStatus.IN_PROGRESS, 0)
    assert (seen.tasks_done, seen.percent_done) == (1, 13)
    assert seen.tasks[0].completed_at is not None
    assert not change(first, waiting=True).tasks[0].waiting
    assert change(second, waiting=True).status == OnboardingStatus.WAITING
    change(second, waiting=False)
    seen = change(first, done=False)
    assert seen.status == OnboardingStatus.NOT_STARTED
    assert seen.tasks[0].completed_at is None


def test_tasks_can_be_added_and_removed_but_one_stays(db, rep, desk):
    save_settings(db, "sales_desk", onboardingTasks=["Only one"])
    onboarding = _start(desk, make_company(db), rep)
    with pytest.raises(BadRequestException, match="at least one"):
        desk.remove_task(onboarding.id, onboarding.tasks[0].id)
    desk.add_task(onboarding.id, "Second")
    desk.remove_task(onboarding.id, onboarding.tasks[0].id)
    desk.add_task(onboarding.id, "Third")
    db.expire_all()
    tasks = desk.build_response(desk.get_by_id(onboarding.id)).tasks
    assert [task.label for task in tasks] == ["Second", "Third"]
    with pytest.raises(NotFoundException):
        desk.remove_task(onboarding.id, uuid4())


def test_completing_needs_every_task_done_and_then_it_is_fixed(db, rep, desk):
    company = make_company(db)
    onboarding = _start(desk, company, rep)
    with pytest.raises(BadRequestException, match="8 left"):
        desk.complete(onboarding.id)
    _tick_all(desk, onboarding)
    ready = desk.build_response(onboarding)
    assert ready.can_complete
    assert ready.status == OnboardingStatus.IN_PROGRESS

    desk.complete(onboarding.id)
    assert desk.build_response(onboarding).status == OnboardingStatus.DONE
    assert company_status(db, company) == "prospect"
    task = onboarding.tasks[0]
    for change in (
        lambda: desk.update_task(
            onboarding.id, task.id, OnboardingTaskUpdate(done=False)
        ),
        lambda: desk.add_task(onboarding.id, "Late idea"),
        lambda: desk.remove_task(onboarding.id, task.id),
        lambda: desk.complete(onboarding.id),
    ):
        with pytest.raises(BadRequestException, match="complete"):
            change()

    desk.reopen(onboarding.id)
    assert onboarding.completed_at is None
    with pytest.raises(BadRequestException, match="not complete"):
        desk.reopen(onboarding.id)


# Lists


def test_tabs_summary_and_order(db, rep, desk):
    today = reporting_date()
    late = _start(desk, make_company(db, "Late"), rep)
    late.target_on = late.start_on = today - timedelta(days=1)
    waiting = _start(desk, make_company(db, "Waiting"), rep)
    desk.update_task(
        waiting.id, waiting.tasks[0].id, OnboardingTaskUpdate(waiting=True)
    )
    done = _start(desk, make_company(db, "Done"), rep)
    _tick_all(desk, done)
    desk.complete(done.id)
    db.flush()

    from app.common.pagination import PaginationParams

    def names(**filters):
        page = desk.list_onboardings(PaginationParams(page=1, per_page=10), **filters)
        return [item.company.name for item in page.items]

    assert names() == ["Late", "Waiting", "Done"]
    assert names(tab="active") == ["Late", "Waiting"]
    assert names(tab="waiting") == ["Waiting"]
    assert names(tab="done") == ["Done"]
    assert names(search="wait") == ["Waiting"]
    assert names(owner_id=uuid4()) == []
    summary = desk.summary()
    assert summary.model_dump() == {
        "active": 2,
        "waiting": 1,
        "done": 1,
        "all": 3,
        "open_tasks": 16,
        "waiting_tasks": 1,
        "late": 1,
    }
    assert desk.build_response(late).is_late


# The API


def test_the_whole_run_over_http(db, client, rep):
    company = make_company(db)
    started = client.post(
        API, json={"companyId": str(company.id), "ownerId": str(rep.id)}
    )
    assert started.status_code == 201, started.text
    body = started.json()
    url = f"{API}/{body['id']}"

    changed = client.patch(
        url, params={"expectedVersion": body["version"]}, json={"notes": "Ask Asha"}
    )
    assert changed.json()["notes"] == "Ask Asha"
    stale = client.patch(
        url, params={"expectedVersion": body["version"]}, json={"notes": "Too late"}
    )
    assert stale.status_code == 409
    added = client.post(f"{url}/tasks", json={"label": "Send the bill"})
    assert added.status_code == 201
    assert client.post(f"{url}/tasks", json={"label": "  "}).status_code == 422
    for task in added.json()["tasks"]:
        client.patch(f"{url}/tasks/{task['id']}", json={"done": True})
    assert client.post(f"{url}/complete").json()["status"] == "done"
    assert client.post(f"{url}/reopen").json()["status"] == "in_progress"
    assert client.get(f"{API}/summary").json()["active"] == 1
    assert (
        client.get(API, params={"tab": "active"}).json()["items"][0]["id"]
        == (body["id"])
    )
    actions = {
        row.action
        for row in db.query(AuditEvent).filter(AuditEvent.entity_type == "onboarding")
    }
    assert {"created", "updated", "task_added", "task_changed", "completed"} <= actions


def test_it_needs_its_module(db, client, rep):
    db.add(
        OwnerModuleSetting(
            owner_profile_id=FIRST_ORGANISATION_ID,
            module_key=ModuleKey.ONBOARDING.value,
            enabled=False,
        )
    )
    db.flush()
    assert client.get(API).status_code == 403


def test_another_organisation_cannot_reach_it(db, rep, desk):
    onboarding = _start(desk, make_company(db), rep)
    onboarding_id, task_id = onboarding.id, onboarding.tasks[0].id
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        db.expire_all()
        theirs = make_company(db, "Theirs")
        for reach in (
            lambda: desk.get_by_id(onboarding_id),
            lambda: desk.complete(onboarding_id),
            lambda: desk.add_task(onboarding_id, "Hello"),
            lambda: desk.update_task(
                onboarding_id, task_id, OnboardingTaskUpdate(done=True)
            ),
        ):
            with pytest.raises(NotFoundException):
                reach()
        assert desk.summary().all == 0
        their_id = theirs.id
    db.expire_all()
    with pytest.raises(NotFoundException):
        desk.start(OnboardingStart(company_id=their_id, owner_id=rep.id))
