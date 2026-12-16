"""Sales Desk onboarding module (issue #41).

Covers:
- auto-creation: closing a deal WON creates its onboarding checklist in
  the SAME transaction (flush-only, visible pre-commit), with the FK pair
  (deal + company), the deal's name as the plan label,
  the design's 7 seeded tasks in exact order, and an audit row; closing
  LOST creates nothing; guards reject non-won deals and duplicates;
- task toggling: done flag + completion timestamps flip both ways, the
  updated record returns server-recomputed percent (43 / 86 per
  Onboarding.svg) and "N of 7" counts, checklist-level completed_at is
  set on the last task and cleared on re-open, unknown positions 404;
- mark complete: remaining steps stamped done, already-complete rejected;
- template versioning: editing the owner-settings template bumps the
  version and never mutates existing checklists; new checklists copy the
  new template; unchanged re-saves do not bump; blank labels rejected.
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.common.audit import AuditEvent
from app.common.dependencies import get_current_user
from app.common.exceptions import NotFoundException
from app.common.pagination import PaginationParams
from app.constants.enums import (
    DealStatus,
    UserRole,
)
from app.constants.settings_defaults import DEFAULT_ONBOARDING_TASKS
from app.main import app
from app.modules.auth.models import User
from app.modules.deals.schemas import DealCloseRequest
from app.modules.deals.service import DealService
from app.modules.onboarding.models import Onboarding
from app.modules.onboarding.service import OnboardingService
from app.modules.owner.service import OwnerService
from app.modules.settings.service import SettingsService
from tests.desk import make_customer, make_deal, make_person

API = "/api/v1/onboardings"

#: The design's 7 tasks — exact labels, exact order (Onboarding.svg).
DESIGN_TASKS = [
    "Kick-off meeting",
    "Tenant & domain setup",
    "Licenses assigned",
    "Data migration",
    "Security baseline",
    "User training",
    "Handover to support",
]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _make_deal(db, owner, customer, **overrides):
    return make_deal(db, owner, customer, **{"name": PLAN, **overrides})


def _acacia(db):
    return make_customer(db, "Acacia Insurance")


PLAN = "Microsoft 365 E5 for 200"


def _win(db, owner, deal):
    """Close a deal WON (which auto-creates its onboarding)."""
    DealService(db, current_user=owner).close(
        deal.id, DealCloseRequest(result="won", note="Great fit.")
    )
    return db.query(Onboarding).filter(Onboarding.deal_id == deal.id).one()


def _svc(db, owner) -> OnboardingService:
    return OnboardingService(db, current_user=owner)


def _audit_rows(db, onboarding_id, action):
    return (
        db.query(AuditEvent)
        .filter(
            AuditEvent.entity_type == "onboarding",
            AuditEvent.entity_id == onboarding_id,
            AuditEvent.action == action,
        )
        .all()
    )


def _install_actor(user: User):
    actor = SimpleNamespace(id=user.id, role=UserRole.ADMIN)
    app.dependency_overrides[get_current_user] = lambda: actor
    return actor


def _remove_actor():
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture(autouse=True)
def _cleanup_actor():
    yield
    _remove_actor()


# --------------------------------------------------------------------------
# Seeded default template (settings defaults)
# --------------------------------------------------------------------------


@pytest.mark.no_db
def test_default_template_is_the_designs_7_tasks_verbatim_in_order():
    assert list(DEFAULT_ONBOARDING_TASKS) == DESIGN_TASKS


@pytest.mark.no_db
def test_percent_is_half_up_and_matches_design_values():
    # Onboarding.svg: 3 of 7 → 43%, 6 of 7 → 86%.
    assert OnboardingService._percent(3, 7) == 43
    assert OnboardingService._percent(6, 7) == 86
    assert OnboardingService._percent(0, 7) == 0
    assert OnboardingService._percent(7, 7) == 100
    # Half-up on exact halves; degenerate zero-total guards to 0.
    assert OnboardingService._percent(1, 8) == 13
    assert OnboardingService._percent(0, 0) == 0


# --------------------------------------------------------------------------
# Auto-creation on won deals
# --------------------------------------------------------------------------


def test_won_deal_creates_onboarding_in_same_transaction(db):
    owner = make_person(db)
    customer = _acacia(db)
    deal = _make_deal(db, owner, customer)

    DealService(db, current_user=owner).close(
        deal.id, DealCloseRequest(result="won", note="Great fit.")
    )

    # Visible pre-commit: the checklist was flushed inside the SAME open
    # transaction as the close — commit/rollback governs the pair.
    onboarding = db.query(Onboarding).filter(Onboarding.deal_id == deal.id).one()
    assert deal.status == DealStatus.WON
    assert onboarding.company.customer_id == customer.id
    assert onboarding.plan_label == PLAN
    assert onboarding.completed_at is None
    assert onboarding.template_version == 1

    # The design's 7 tasks, verbatim, in exact order, all undone.
    assert [t.position for t in onboarding.tasks] == [1, 2, 3, 4, 5, 6, 7]
    assert [t.label for t in onboarding.tasks] == DESIGN_TASKS
    assert all(not t.done and t.completed_at is None for t in onboarding.tasks)

    # Audited in the same transaction (common/audit.py contract).
    rows = _audit_rows(db, onboarding.id, "created")
    assert len(rows) == 1
    assert rows[0].after["plan_label"] == PLAN
    assert rows[0].after["tasks_total"] == 7


def test_lost_deal_creates_no_onboarding(db):
    owner = make_person(db)
    customer = _acacia(db)
    deal = _make_deal(db, owner, customer)

    DealService(db, current_user=owner).close(
        deal.id,
        DealCloseRequest(result="lost", reason="Price too high", note="Too dear."),
    )
    assert db.query(Onboarding).count() == 0


def test_a_company_has_one_onboarding_under_way(db):
    owner = make_person(db)
    customer = _acacia(db)
    first = _win(db, owner, _make_deal(db, owner, customer))
    second = _make_deal(db, owner, customer)
    deals = DealService(db, current_user=owner)
    deals.close(second.id, DealCloseRequest(result="won"))
    assert db.query(Onboarding).count() == 1

    # Once that one is done, the next win starts another.
    _svc(db, owner).mark_complete(first.id)
    third = _win(db, owner, _make_deal(db, owner, customer))
    assert third.id != first.id


def test_winning_a_reopened_deal_again_keeps_its_onboarding(db):
    owner = make_person(db)
    deal = _make_deal(db, owner, _acacia(db))
    onboarding = _win(db, owner, deal)
    _svc(db, owner).mark_complete(onboarding.id)
    DealService(db, current_user=owner).reopen(deal.id)
    assert _win(db, owner, deal).id == onboarding.id


def test_close_won_endpoint_returns_deal_and_creates_checklist(db, client):
    owner = make_person(db)
    customer = _acacia(db)
    deal = _make_deal(db, owner, customer)
    _install_actor(owner)

    resp = client.post(
        f"/api/v1/deals/{deal.id}/close",
        json={"result": "won", "note": "Great fit."},
    )
    assert resp.status_code == 200
    onboarding = db.query(Onboarding).filter(Onboarding.deal_id == deal.id).one()
    assert onboarding.plan_label == PLAN


# --------------------------------------------------------------------------
# List endpoint (screen contract)
# --------------------------------------------------------------------------


def test_list_returns_screen_contract_fields(db, client):
    owner = make_person(db)
    customer = _acacia(db)
    deal = _make_deal(db, owner, customer)
    onboarding = _win(db, owner, deal)
    svc = _svc(db, owner)
    svc.toggle_task(onboarding.id, 1)
    svc.toggle_task(onboarding.id, 2)
    svc.toggle_task(onboarding.id, 3)
    _install_actor(owner)

    resp = client.get(API)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["company_name"] == "Acacia Insurance"
    assert item["plan_label"] == PLAN
    assert item["percent_complete"] == 43
    assert item["tasks_completed"] == 3
    assert item["tasks_total"] == 7
    # Steps expose exactly {position, label, done, completed_at}.
    assert [s["position"] for s in item["steps"]] == [1, 2, 3, 4, 5, 6, 7]
    assert [s["label"] for s in item["steps"]] == DESIGN_TASKS
    assert item["steps"][0]["done"] is True
    assert item["steps"][0]["completed_at"] is not None
    assert item["steps"][6]["done"] is False
    assert item["steps"][6]["completed_at"] is None


def test_list_search_matches_company_and_plan_label(db, client):
    owner = make_person(db)
    acacia = make_customer(db, name="Acacia Insurance")
    highlands = make_customer(db, name="Highlands Coffee Exporters")
    _win(db, owner, _make_deal(db, owner, acacia))
    _win(
        db,
        owner,
        _make_deal(db, owner, highlands, name="Business Standard"),
    )
    _install_actor(owner)

    resp = client.get(API, params={"search": "Highlands"})
    assert [i["company_name"] for i in resp.json()["items"]] == [
        "Highlands Coffee Exporters"
    ]
    resp = client.get(API, params={"search": "Business Standard"})
    assert [i["plan_label"] for i in resp.json()["items"]] == ["Business Standard"]


# --------------------------------------------------------------------------
# Task toggling
# --------------------------------------------------------------------------


def test_toggle_flips_done_and_completion_timestamps_both_ways(db):
    owner = make_person(db)
    customer = _acacia(db)
    onboarding = _win(db, owner, _make_deal(db, owner, customer))
    svc = _svc(db, owner)

    svc.toggle_task(onboarding.id, 4)
    task = next(t for t in onboarding.tasks if t.position == 4)
    assert task.done is True
    assert task.completed_at is not None
    assert len(_audit_rows(db, onboarding.id, "task_toggled")) == 1

    svc.toggle_task(onboarding.id, 4)
    assert task.done is False
    assert task.completed_at is None
    assert len(_audit_rows(db, onboarding.id, "task_toggled")) == 2


def test_toggle_endpoint_returns_reconciliation_payload(db, client):
    """The optimistic UI reconciles against the server-recomputed record."""
    owner = make_person(db)
    customer = _acacia(db)
    onboarding = _win(db, owner, _make_deal(db, owner, customer))
    _install_actor(owner)

    for position in (1, 2, 3):
        resp = client.post(f"{API}/{onboarding.id}/tasks/{position}/toggle")
        assert resp.status_code == 200
    body = resp.json()
    assert body["percent_complete"] == 43
    assert body["tasks_completed"] == 3
    assert body["tasks_total"] == 7
    assert body["is_complete"] is False

    for position in (4, 5, 6):
        body = client.post(f"{API}/{onboarding.id}/tasks/{position}/toggle").json()
    assert body["percent_complete"] == 86
    assert body["tasks_completed"] == 6

    # Un-toggling reconciles downwards too.
    body = client.post(f"{API}/{onboarding.id}/tasks/1/toggle").json()
    assert body["percent_complete"] == 71
    assert body["tasks_completed"] == 5
    assert body["steps"][0]["done"] is False
    assert body["steps"][0]["completed_at"] is None


def test_last_task_completes_checklist_and_reopen_clears_it(db):
    owner = make_person(db)
    customer = _acacia(db)
    onboarding = _win(db, owner, _make_deal(db, owner, customer))
    svc = _svc(db, owner)

    for position in range(1, 8):
        svc.toggle_task(onboarding.id, position)
    assert onboarding.is_complete
    assert onboarding.completed_at is not None

    svc.toggle_task(onboarding.id, 7)
    assert not onboarding.is_complete
    assert onboarding.completed_at is None


def test_toggle_unknown_position_or_onboarding_is_404(db, client):
    owner = make_person(db)
    customer = _acacia(db)
    onboarding = _win(db, owner, _make_deal(db, owner, customer))
    svc = _svc(db, owner)

    with pytest.raises(NotFoundException):
        svc.toggle_task(onboarding.id, 8)
    with pytest.raises(NotFoundException):
        svc.toggle_task(uuid4(), 1)

    _install_actor(owner)
    assert client.post(f"{API}/{onboarding.id}/tasks/99/toggle").status_code == 404
    assert client.post(f"{API}/{uuid4()}/tasks/1/toggle").status_code == 404


# --------------------------------------------------------------------------
# Mark complete
# --------------------------------------------------------------------------


def test_mark_complete_stamps_all_remaining_tasks(db, client):
    owner = make_person(db)
    customer = _acacia(db)
    onboarding = _win(db, owner, _make_deal(db, owner, customer))
    svc = _svc(db, owner)
    svc.toggle_task(onboarding.id, 1)
    _install_actor(owner)

    resp = client.post(f"{API}/{onboarding.id}/complete")
    assert resp.status_code == 200
    body = resp.json()
    assert body["percent_complete"] == 100
    assert body["tasks_completed"] == 7
    assert body["is_complete"] is True
    assert body["completed_at"] is not None
    assert all(s["done"] and s["completed_at"] for s in body["steps"])
    assert len(_audit_rows(db, onboarding.id, "completed")) == 1

    # Already complete → 400.
    assert client.post(f"{API}/{onboarding.id}/complete").status_code == 400


# --------------------------------------------------------------------------
# Template versioning (Settings > Sales Desk)
# --------------------------------------------------------------------------

NEW_TEMPLATE = ["Kick-off meeting", "Provisioning", "Go-live review"]


def _set_template(db, tasks) -> None:
    """Save the Sales Desk onboarding tasks (None: the built-in default)."""
    admin = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
    SettingsService(db, current_user=admin).save_section(
        "sales_desk",
        {
            "onboardingTasks": list(
                tasks if tasks is not None else DEFAULT_ONBOARDING_TASKS
            )
        },
    )
    db.flush()


def test_changing_template_never_mutates_existing_checklists(db):
    owner = make_person(db)
    customer = _acacia(db)
    existing = _win(db, owner, _make_deal(db, owner, customer))
    assert existing.template_version == 1

    _set_template(db, NEW_TEMPLATE)
    assert OwnerService(db).onboarding_template().version == 2

    # The existing checklist copied its tasks at create time — untouched.
    db.expire_all()
    assert [t.label for t in existing.tasks] == DESIGN_TASKS
    assert existing.template_version == 1

    # A new win copies the NEW template and snapshots the new version.
    other = make_customer(db, "Highlands Coffee")
    fresh = _win(db, owner, _make_deal(db, owner, other))
    assert [t.label for t in fresh.tasks] == NEW_TEMPLATE
    assert [t.position for t in fresh.tasks] == [1, 2, 3]
    assert fresh.template_version == 2

    # Counts follow the checklist's own template, not the global default.
    response = _svc(db, owner).build_response(fresh)
    assert response.tasks_total == 3
    assert response.percent_complete == 0


def test_unchanged_template_resave_does_not_bump_version(db):
    _set_template(db, list(DEFAULT_ONBOARDING_TASKS))  # equals the default
    assert OwnerService(db).onboarding_template().version == 1

    _set_template(db, NEW_TEMPLATE)
    assert OwnerService(db).onboarding_template().version == 2
    _set_template(db, NEW_TEMPLATE)  # identical re-save
    assert OwnerService(db).onboarding_template().version == 2

    # Resetting to the built-in default is a real change again.
    _set_template(db, None)
    template = OwnerService(db).onboarding_template()
    assert template.version == 3
    assert template.tasks == DESIGN_TASKS


def test_settings_expose_resolved_template_and_validate(db, client):
    owner = make_person(db)
    _install_actor(owner)

    resp = client.get("/api/v1/settings")
    assert resp.status_code == 200
    section = next(s for s in resp.json()["sections"] if s["key"] == "sales_desk")
    assert section["value"]["onboardingTasks"] == DESIGN_TASKS
    assert section["value"]["onboardingTemplateVersion"] == 1

    resp = client.put(
        "/api/v1/settings/sales_desk", json={"value": {"onboardingTasks": NEW_TEMPLATE}}
    )
    assert resp.status_code == 200
    assert resp.json()["value"]["onboardingTasks"] == NEW_TEMPLATE
    assert resp.json()["value"]["onboardingTemplateVersion"] == 2

    # Blank labels and empty templates are rejected.
    for tasks in (["ok", "  "], []):
        resp = client.put(
            "/api/v1/settings/sales_desk", json={"value": {"onboardingTasks": tasks}}
        )
        assert resp.status_code == 422


def test_list_pagination_window(db):
    owner = make_person(db)
    for name in ("Acacia", "Baobab", "Cedar"):
        _win(db, owner, _make_deal(db, owner, make_customer(db, name)))

    svc = _svc(db, owner)
    page = svc.list_onboardings(PaginationParams(page=1, per_page=2))
    assert len(page.items) == 2
    assert page.metadata.has_next is True
    page2 = svc.list_onboardings(PaginationParams(page=2, per_page=2))
    assert len(page2.items) == 1
    assert page2.metadata.has_next is False
