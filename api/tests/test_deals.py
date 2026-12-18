"""Sales Desk deals: the pipeline rules, history, follow-ups, filters and totals."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.reporting_time import reporting_date
from app.constants.enums import DealCloseWindow, DealStage, QuoteStatus
from app.modules.deals import rules
from app.modules.deals.models import Deal
from app.modules.deals.schemas import DealCloseRequest
from app.modules.deals.service import DealService
from app.modules.onboarding.models import Onboarding
from app.modules.quotes.models import Quote
from tests.conftest import USING_POSTGRES, auth_headers, create_organisation
from tests.desk import (
    join,
    make_company,
    make_customer,
    make_deal,
    make_person,
    save_settings,
)

pytestmark = pytest.mark.skipif(not USING_POSTGRES, reason="needs PostgreSQL")

API = "/api/v1/deals"


def day(offset: int) -> date:
    return reporting_date() + timedelta(days=offset)


@pytest.fixture
def rep(db):
    return make_person(db)


@pytest.fixture
def company(db):
    return make_company(db)


@pytest.fixture
def call(client, db, rep):
    """Call the API as the rep and check the status."""

    def _call(method, path="", status=200, organisation=None, **kwargs):
        db.commit()
        headers = auth_headers(rep, organisation) if organisation else auth_headers(rep)
        response = client.request(method, f"{API}{path}", headers=headers, **kwargs)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    return _call


def history(deal: dict) -> list[tuple[str, str]]:
    """What happened, oldest first."""
    return [(line["type"], line["note"]) for line in reversed(deal["activities"])]


def touch(db, deal, days_ago: int) -> None:
    """Make the deal's history that old."""
    for line in deal.activities:
        line.activity_date = day(-days_ago)
    db.flush()


def add_quote(db, deal, status=QuoteStatus.DRAFT) -> Quote:
    customer = make_customer(db, f"Quoted {uuid4().hex[:6]}")
    quote = Quote(
        quote_number=f"QTE-{uuid4().hex[:8]}",
        quote_reference=uuid4().hex[:8],
        customer_id=customer.id,
        deal_id=deal.id,
        transaction_date=day(0),
        due_date=day(30),
        status=status,
        currency="USD",
        subtotal=Decimal("1.00"),
        tax_total=Decimal("0.00"),
        total_due=Decimal("1.00"),
    )
    db.add(quote)
    db.flush()
    return quote


# Adding


def test_a_deal_starts_open_with_a_number_and_a_first_line(db, rep, call, company):
    made = call(
        "POST",
        status=201,
        json={
            "companyId": str(company.id),
            "ownerId": str(rep.id),
            "name": " Premium rollout ",
            "description": "80 people",
            "value": "12000",
            "expectedClose": day(30).isoformat(),
        },
    )
    assert (made["deal_number"], made["name"]) == ("DL-0001", "Premium rollout")
    assert (made["status"], made["stage"]) == ("open", "activation")
    assert made["currency"] == company.currency
    assert history(made) == [("note", "Opportunity created — 80 people")]
    assert (made["probability"], made["weighted_value"]) == ("10.00", "1200.00")
    assert made["company"] == {
        "id": str(company.id),
        "name": "Savanna Tours",
        "contact": None,
        "customer_id": None,
    }
    assert make_deal(db, rep, company).deal_number == "DL-0002"
    event = db.query(AuditEvent).filter_by(entity_type="deal", action="created").first()
    assert event.actor_id == rep.id


def test_a_deal_can_start_at_any_stage_with_its_own_probability(call, rep, company):
    made = call(
        "POST",
        status=201,
        json={
            "companyId": str(company.id),
            "ownerId": str(rep.id),
            "name": "Renewal",
            "value": "1000",
            "expectedClose": day(5).isoformat(),
            "stage": "negotiation",
            "probability": 35,
            "followUp": {"date": day(0).isoformat(), "type": "meeting"},
        },
    )
    assert (made["stage"], made["probability"]) == ("negotiation", "35.00")
    assert made["weighted_value"] == "350.00"
    assert made["follow_up"] == {
        "date": day(0).isoformat(),
        "type": "meeting",
        "note": None,
        "overdue": False,
    }


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"name": " "}, 422),
        ({"value": "-1"}, 422),
        ({"probability": 101}, 422),
        ({"probability": 10.5}, 422),
        ({"expectedClose": None}, 422),
        ({"currency": "EUR"}, 400),
        ({"followUp": {"date": "2020-01-01"}}, 400),
        ({"companyId": str(uuid4())}, 404),
        ({"ownerId": str(uuid4())}, 404),
    ],
)
def test_bad_input_is_refused(call, rep, company, change, status):
    body = {
        "companyId": str(company.id),
        "ownerId": str(rep.id),
        "name": "Renewal",
        "expectedClose": day(5).isoformat(),
    }
    call("POST", status=status, json={**body, **change})


def test_a_customers_company_gets_billing_in_the_deals_currency(db, rep):
    customer = make_customer(db)
    db.query(type(customer.billing_profiles[0])).filter_by(currency="USD").delete()
    db.refresh(customer)
    make_deal(db, rep, customer, currency="USD")
    db.refresh(customer)
    assert {p.currency for p in customer.billing_profiles} == {"KES", "USD"}


def test_an_inactive_customer_takes_no_new_deals(db, rep, call):
    customer = make_customer(db)
    linked = make_company(db, customer_id=customer.id)
    customer.status = "inactive"
    call(
        "POST",
        status=400,
        json={
            "companyId": str(linked.id),
            "ownerId": str(rep.id),
            "name": "Renewal",
            "expectedClose": day(5).isoformat(),
        },
    )


# Moving


def test_stages_move_freely_and_forget_the_set_probability(db, rep, call, company):
    deal = make_deal(db, rep, company, probability=80)
    for stage, label in (("negotiation", "Negotiation"), ("qualification", None)):
        moved = call("POST", f"/{deal.id}/stage", json={"stage": stage})
        assert moved["stage"] == stage
        if label:
            assert history(moved)[-1] == (
                "stage",
                f"Moved from Activation to {label}",
            )
    assert moved["probability_override"] is None
    assert moved["probability"] == "25.00"
    same = call("POST", f"/{deal.id}/stage", json={"stage": "qualification"})
    assert len(same["activities"]) == 3
    assert same["version"] == moved["version"]


def test_probabilities_come_from_the_settings(db, rep, call, company):
    deal = make_deal(db, rep, company, value=1000)
    save_settings(
        db,
        "sales_desk",
        stageProbabilities={
            "activation": "0.2",
            "qualification": "0.3",
            "proposal_quote": "0.5",
            "negotiation": "0.9",
        },
    )
    assert call("GET", f"/{deal.id}")["weighted_value"] == "200.00"


def test_winning_closes_the_deal_and_starts_onboarding_once(db, rep, call, company):
    first = make_deal(db, rep, company, follow_up={"date": day(3)})
    second = make_deal(db, rep, company)
    won = call("POST", f"/{first.id}/close", json={"result": "won"})
    assert (won["status"], won["probability"]) == ("won", "100.00")
    assert (won["closed_on"], won["follow_up"]) == (day(0).isoformat(), None)
    assert history(won)[-1] == ("won", "Deal won")
    call("POST", f"/{second.id}/close", json={"result": "won", "note": "Signed"})
    assert db.query(Onboarding).filter_by(company_id=company.id).count() == 1
    call("POST", f"/{first.id}/close", status=400, json={"result": "won"})


def test_losing_needs_a_reason(db, rep, call, company):
    deal = make_deal(db, rep, company)
    path = f"/{deal.id}/close"
    call("POST", path, status=422, json={"result": "lost"})
    call("POST", path, status=422, json={"result": "lost", "reason": "Bored"})
    call("POST", path, status=422, json={"result": "won", "reason": "No budget"})
    lost = call(
        "POST",
        path,
        json={"result": "lost", "reason": "Price too high", "note": "20% over"},
    )
    assert history(lost)[-1] == ("lost", "Price too high — 20% over")
    assert (lost["probability"], lost["weighted_value"]) == ("0.00", "0.00")
    assert db.query(Onboarding).count() == 0


def test_reopening_goes_back_to_negotiation(db, rep, call, company):
    deal = make_deal(db, rep, company, expected_close=day(-3), probability=70)
    late = make_deal(db, rep, company, expected_close=day(40))
    for each in (deal, late):
        call("POST", f"/{each.id}/close", json={"result": "won"})
    opened = call("POST", f"/{deal.id}/reopen")
    assert (opened["status"], opened["stage"]) == ("open", "negotiation")
    assert opened["probability_override"] is None
    assert opened["closed_on"] is opened["close_reason"] is None
    assert opened["expected_close"] == day(14).isoformat()
    assert history(opened)[-1] == ("stage", "Reopened (was Won)")
    # A close date still ahead stays, and so does the onboarding.
    later = call("POST", f"/{late.id}/reopen")
    assert later["expected_close"] == day(40).isoformat()
    assert db.query(Onboarding).count() == 1
    call("POST", f"/{deal.id}/reopen", status=400)


def test_parking_and_resuming(db, rep, call, company):
    deal = make_deal(db, rep, company, stage="proposal_quote")
    body = {"parkedUntil": day(0).isoformat(), "note": "Budget frozen"}
    call("POST", f"/{deal.id}/park", status=400, json=body)
    body["parkedUntil"] = day(20).isoformat()
    parked = call("POST", f"/{deal.id}/park", json=body)
    assert (parked["status"], parked["parked_until"]) == (
        "parked",
        day(20).isoformat(),
    )
    # A date as people write it.
    assert f"until {day(20):%d %b %Y} — Budget frozen" in history(parked)[-1][1]
    call("POST", f"/{deal.id}/stage", status=400, json={"stage": "activation"})
    back = call("POST", f"/{deal.id}/resume")
    assert (back["status"], back["stage"]) == ("open", "proposal_quote")
    assert back["parked_until"] is None
    call("POST", f"/{deal.id}/resume", status=400)


# History and follow-ups


def test_logging_sets_keeps_or_clears_the_next_follow_up(db, rep, call, company):
    deal = make_deal(db, rep, company)
    path = f"/{deal.id}/activities"
    logged = call(
        "POST",
        path,
        status=201,
        json={
            "type": "call",
            "note": " Spoke to Amina ",
            "activityDate": day(0).isoformat(),
            "followUp": {"date": day(2).isoformat(), "type": "email", "note": "Send"},
        },
    )
    assert history(logged)[-1] == ("call", "Spoke to Amina")
    assert logged["last_activity_type"] == "call"
    assert logged["follow_up"]["type"] == "email"
    kept = call("POST", path, status=201, json={"note": "Thinking"})
    assert kept["follow_up"]["type"] == "email"
    assert kept["activities"][0]["author"]["name"] == "Tabitha Kimani"
    cleared = call("POST", path, status=201, json={"note": "Done", "followUp": None})
    assert cleared["follow_up"] is None

    call("POST", path, status=422, json={"note": " "})
    call("POST", path, status=422, json={"type": "won", "note": "Cheat"})
    call(
        "POST", path, status=400, json={"note": "x", "activityDate": day(1).isoformat()}
    )


def test_an_older_line_takes_its_place_in_the_history(db, rep, call, company):
    deal = make_deal(db, rep, company)
    old = day(-5).isoformat()
    logged = call(
        "POST",
        f"/{deal.id}/activities",
        status=201,
        json={"note": "Met at the fair", "activityDate": old},
    )
    assert history(logged)[0] == ("note", "Met at the fair")
    assert logged["last_activity_on"] == day(0).isoformat()


def test_planning_and_clearing_a_follow_up(db, rep, call, company):
    deal = make_deal(db, rep, company)
    path = f"/{deal.id}/follow-up"
    planned = call("PUT", path, json={"date": day(0).isoformat()})
    assert planned["follow_up"]["type"] == "call"
    call("PUT", path, status=400, json={"date": day(-1).isoformat()})
    assert call("DELETE", path)["follow_up"] is None
    call("POST", f"/{deal.id}/close", json={"result": "won"})
    call("PUT", path, status=400, json={"date": day(1).isoformat()})


# Changing and deleting


def test_changes_to_the_owner_and_value_are_logged(db, rep, call, company):
    other = make_person(db, "Joy", "Nduta")
    deal = make_deal(db, rep, company)
    changed = call(
        "PUT",
        f"/{deal.id}?expectedVersion=1",
        json={
            "ownerId": str(other.id),
            "value": "500",
            "name": "Renamed",
            "stage": "qualification",
        },
    )
    assert history(changed)[1:] == [
        ("stage", "Moved from Activation to Qualification"),
        ("note", "Reassigned to Joy Nduta"),
        ("note", "Value changed to USD 500.00"),
    ]
    assert changed["owner"]["name"] == "Joy Nduta"
    call("PUT", f"/{deal.id}?expectedVersion=1", status=409, json={"name": "Late"})
    event = db.query(AuditEvent).filter_by(entity_type="deal", action="updated").one()
    assert event.before["name"] == "Business Premium rollout"
    assert set(event.after) == {"name", "owner_id", "value", "stage"}


def test_the_company_and_currency_lock_with_the_first_quote(db, rep, call, company):
    deal = make_deal(db, rep, company)
    other = make_company(db, "Baobab")
    moved = call(
        "PUT",
        f"/{deal.id}?expectedVersion=1",
        json={"companyId": str(other.id), "currency": "KES"},
    )
    assert (moved["company"]["name"], moved["currency"]) == ("Baobab", "KES")
    assert moved["has_quotes"] is False
    add_quote(db, deal)
    path = f"/{deal.id}?expectedVersion=2"
    call("PUT", path, status=400, json={"companyId": str(company.id)})
    call("PUT", path, status=400, json={"currency": "USD"})
    # Sending the same values, or changing anything else, is fine.
    same = call("PUT", path, json={"currency": "KES", "value": "7"})
    assert same["has_quotes"] is True


def test_a_closed_deal_keeps_its_stage_company_and_currency(db, rep, call, company):
    deal = make_deal(db, rep, company)
    call("POST", f"/{deal.id}/close", json={"result": "won"})
    path = f"/{deal.id}?expectedVersion=2"
    for change in ({"stage": "negotiation"}, {"probability": 5}, {"currency": "KES"}):
        call("PUT", path, status=400, json=change)
    assert call("PUT", path, json={"description": "Signed in June"})["version"] == 3


def test_deleting(db, rep, call, client, company):
    draft, sent, won = (make_deal(db, rep, company) for _ in range(3))
    quote = add_quote(db, draft)
    add_quote(db, sent, QuoteStatus.SENT)
    call("POST", f"/{won.id}/close", json={"result": "won"})
    manager = make_person(db, "Joy", "Nduta", role="manager")
    db.commit()

    def delete(deal, status):
        response = client.delete(f"{API}/{deal.id}", headers=auth_headers(manager))
        assert response.status_code == status, response.text

    delete(draft, 204)
    call("GET", f"/{draft.id}", status=404)
    delete(sent, 400)
    delete(won, 400)
    db.refresh(quote)
    assert quote.deal_id is None
    event = db.query(AuditEvent).filter_by(action="hard_deleted").one()
    assert event.before["deal_number"] == "DL-0001"



def test_only_a_manager_or_admin_deletes_a_deal(db, rep, call, company):
    """Deleting is for good, so a member, even the owner, is refused."""
    deal = make_deal(db, rep, company)
    call("DELETE", f"/{deal.id}", status=403)
    assert call("GET", f"/{deal.id}")["id"] == str(deal.id)


# What needs attention


def test_a_deal_stalls_after_fourteen_quiet_days(db, rep, call, company):
    quiet, fresh = make_deal(db, rep, company), make_deal(db, rep, company)
    touch(db, quiet, 15)
    touch(db, fresh, 14)
    found = call("GET", f"/{quiet.id}")
    assert (found["is_stalled"], found["idle_days"]) == (True, 15)
    assert found["needs_attention"] is True
    assert call("GET", f"/{fresh.id}")["is_stalled"] is False


def test_the_filters_pick_the_deals_the_rows_mark(db, rep, call, company):
    stalled = make_deal(db, rep, company, name="Stalled")
    touch(db, stalled, 20)
    make_deal(db, rep, company, name="Late", expected_close=day(-1))
    chase = make_deal(db, rep, company, name="Chase", follow_up={"date": day(0)})
    chase.follow_up_on = day(-1)
    make_deal(db, rep, company, name="Soon", expected_close=day(14))
    make_deal(db, rep, company, name="Big", value=10000)
    make_deal(db, rep, company, name="Big KES", value=999999, currency="KES")
    closed = make_deal(db, rep, company, name="Closed", value=10**6)
    touch(db, closed, 30)
    DealService(db, current_user=rep).close(closed.id, DealCloseRequest(result="won"))

    def names(**params):
        return {row["name"] for row in call("GET", params=params)["items"]}

    assert names(focus="stalled") == {"Stalled"}
    assert names(focus="follow_up_overdue") == {"Chase"}
    assert names(focus="attention") == {"Stalled", "Late", "Chase"}
    assert names(focus="closing_soon") == {"Soon"}
    assert names(close="overdue") == {"Late"}
    # 11,880 dollars is the helper's value; the shilling deal is just below.
    assert names(focus="high_value") == {"Stalled", "Late", "Chase", "Soon", "Big"}
    for row in call("GET")["items"]:
        assert row["needs_attention"] == (row["name"] in names(focus="attention"))

    counts = call("GET", "/summary", params={"currency": "USD"})["attention"]
    assert counts == {
        "attention": 3,
        "high_value": 5,
        "follow_up_overdue": 1,
        "closing_soon": 1,
        "stalled": 1,
    }


def test_the_high_value_threshold_is_a_setting(db, rep, call, company):
    deal = make_deal(db, rep, company, value=600)
    assert call("GET", f"/{deal.id}")["is_high_value"] is False
    save_settings(db, "sales_desk", highValue={"USD": "500"})
    assert call("GET", f"/{deal.id}")["is_high_value"] is True


# The list and its totals


def test_the_list_orders_open_parked_then_closed(db, rep, call, company):
    service = DealService(db, current_user=rep)
    for name, close_in in (("Later", 50), ("Sooner", 5)):
        make_deal(db, rep, company, name=name, expected_close=day(close_in))
    parked = make_deal(db, rep, company, name="Parked", expected_close=day(1))
    service.park(parked.id, day(9), "Wait")
    for name, ago in (("Old win", 9), ("New win", 2)):
        won = make_deal(db, rep, company, name=name)
        service.close(won.id, DealCloseRequest(result="won"))
        won.closed_at = datetime.now(UTC) - timedelta(days=ago)
    undated = make_deal(db, rep, company, name="Undated")
    undated.expected_close = None

    listed = call("GET", params={"withTotal": True})
    assert [row["name"] for row in listed["items"]] == [
        "Sooner",
        "Later",
        "Undated",
        "Parked",
        "New win",
        "Old win",
    ]
    assert listed["metadata"]["total"] == 6
    won = call("GET", params={"tab": "won", "per_page": 1})
    assert [row["name"] for row in won["items"]] == ["New win"]
    assert won["metadata"]["has_next"] is True


def test_filters_by_rep_company_stage_currency_and_text(db, rep, call, company):
    other = make_person(db, "Joy", "Nduta")
    baobab = make_company(db, "Baobab")
    make_deal(db, rep, company, name="One")
    make_deal(db, other, baobab, name="Two", stage="negotiation", currency="KES")

    def names(**params):
        return [row["name"] for row in call("GET", params=params)["items"]]

    assert names(ownerId=str(other.id)) == ["Two"]
    assert names(companyId=str(company.id)) == ["One"]
    assert names(stage="negotiation") == ["Two"]
    assert names(currency="USD") == ["One"]
    for text in ("two", "DL-0002", "baob"):
        assert names(search=text) == ["Two"]
    call("GET", status=422, params={"focus": "everything"})


def test_totals_stay_in_one_currency(db, rep, call, company):
    make_deal(db, rep, company, value=1000)
    make_deal(db, rep, company, value=2000, stage="negotiation", probability=50)
    make_deal(db, rep, company, value=70000, currency="KES")
    lost = make_deal(db, rep, company, value=9)
    DealService(db, current_user=rep).close(
        lost.id, DealCloseRequest(result="lost", reason="No budget")
    )

    dollars = call("GET", "/summary", params={"currency": "USD"})
    assert (dollars["open_value"], dollars["weighted_value"]) == ("3000.00", "1100.00")
    assert (dollars["all"], dollars["open"], dollars["lost"]) == (3, 2, 1)
    assert [(s["stage"], s["deal_count"]) for s in dollars["stages"]] == [
        ("activation", 1),
        ("qualification", 0),
        ("proposal_quote", 0),
        ("negotiation", 1),
    ]
    assert dollars["open_by_currency"] == {"KES": 1, "USD": 2}

    # Without one, the organisation's own currency; nothing is converted.
    base = call("GET", "/summary")
    assert (base["currency"], base["open_value"]) == ("KES", "70000.00")


@pytest.mark.parametrize(
    ("window", "inside", "outside"),
    [
        (DealCloseWindow.NEXT_30_DAYS, ["2026-05-10", "2026-06-09"], ["2026-05-09"]),
        (DealCloseWindow.THIS_MONTH, ["2026-05-01", "2026-05-31"], ["2026-06-01"]),
        (DealCloseWindow.THIS_QUARTER, ["2026-04-01", "2026-06-30"], ["2026-07-01"]),
        (DealCloseWindow.NEXT_QUARTER, ["2026-07-01", "2026-09-30"], ["2026-10-01"]),
    ],
)
def test_close_windows(db, rep, company, window, inside, outside):
    days = [date.fromisoformat(value) for value in inside + outside]
    for value in days:
        make_deal(db, rep, company, name=str(value), expected_close=value)
    found = db.query(Deal.name).filter(
        rules.close_window_filter(window, date(2026, 5, 10))
    )
    assert sorted(row.name for row in found) == inside


def test_a_closed_deal_counts_on_the_day_it_closed(db, rep, company):
    deal = make_deal(db, rep, company, expected_close=date(2026, 5, 20))
    DealService(db, current_user=rep).close(deal.id, DealCloseRequest(result="won"))
    # 22:30 UTC on 30 April is already 1 May in Nairobi.
    deal.closed_at = datetime(2026, 4, 30, 22, 30, tzinfo=UTC)
    db.flush()
    for today, found in ((date(2026, 5, 10), 1), (date(2026, 4, 10), 0)):
        rule = rules.close_window_filter(DealCloseWindow.THIS_MONTH, today)
        assert db.query(Deal).filter(rule).count() == found


# Organisations


def test_another_organisation_reaches_no_deal(db, rep, call, company):
    deal = make_deal(db, rep, company)
    beta = create_organisation(db, "Beta", "beta")
    join(db, rep, beta)
    inside = {"organisation": beta.id}
    assert call("GET", **inside)["items"] == []
    assert call("GET", "/summary", **inside)["all"] == 0
    for method, path, body in (
        ("GET", "", None),
        ("PUT", "?expectedVersion=1", {"name": "Mine"}),
        ("POST", "/stage", {"stage": "negotiation"}),
        ("POST", "/activities", {"note": "Hello"}),
        ("PUT", "/follow-up", {"date": day(1).isoformat()}),
        ("DELETE", "/follow-up", None),
        ("POST", "/close", {"result": "won"}),
        ("POST", "/reopen", None),
        ("POST", "/park", {"parkedUntil": day(5).isoformat(), "note": "x"}),
        ("POST", "/resume", None),
        ("DELETE", "", None),
    ):
        call(method, f"/{deal.id}{path}", status=404, json=body, **inside)
    call(
        "POST",
        status=404,
        json={
            "companyId": str(company.id),
            "ownerId": str(rep.id),
            "name": "Copy",
            "expectedClose": day(5).isoformat(),
        },
        **inside,
    )
    # Each organisation counts its own deals from 1.
    with tenancy.organisation_scope(beta.id, db):
        assert make_deal(db, rep, make_company(db)).deal_number == "DL-0001"


def test_the_database_refuses_a_company_of_another_organisation(db, rep, company):
    db.commit()
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        db.add(
            Deal(
                deal_number="DL-0001",
                name="Sneaky",
                company_id=company.id,
                owner_id=rep.id,
                value=1,
                currency="USD",
                stage=DealStage.ACTIVATION,
                status="open",
            )
        )
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
