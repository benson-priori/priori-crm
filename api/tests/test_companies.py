"""Sales Desk companies: adding, linking to a customer, status and separation."""

from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.exceptions import BadRequestException
from app.modules.companies.models import Company
from app.modules.customers.models import Customer
from app.modules.customers.service import CustomerService
from app.modules.deals.schemas import DealCloseRequest
from app.modules.deals.service import DealService
from app.modules.onboarding.models import Onboarding
from app.modules.onboarding.schemas import OnboardingTaskUpdate
from app.modules.onboarding.service import OnboardingService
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

API = "/api/v1/sales-desk/companies"


@pytest.fixture
def rep(db):
    return make_person(db)


@pytest.fixture
def manager(db):
    return make_person(db, "Grace", "Njeri", role="manager")


@pytest.fixture
def call(client, db):
    """Call the API as a person and check the status."""

    def _call(person, method, path="", status=200, organisation=None, **kwargs):
        db.commit()
        headers = (
            auth_headers(person, organisation) if organisation else auth_headers(person)
        )
        response = client.request(method, f"{API}{path}", headers=headers, **kwargs)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    return _call


def win(db, rep, deal):
    return DealService(db, current_user=rep).close(
        deal.id, DealCloseRequest(result="won")
    )


# Adding and changing


def test_a_new_company_is_a_prospect_and_no_customer(db, rep, call):
    made = call(
        rep,
        "POST",
        status=201,
        json={
            "name": "  Savanna Tours ",
            "industry": "Travel",
            "contact": "Amina Yusuf",
            "email": "amina@savanna.example",
            "phone": "0720 114 220",
            "tenantDomain": "savanna.example",
            "ownerId": str(rep.id),
        },
    )
    assert (made["name"], made["status"], made["customer"]) == (
        "Savanna Tours",
        "prospect",
        None,
    )
    # The organisation's base currency when none is sent.
    assert made["currency"] == "KES"
    assert made["owner"]["initials"] == "TK"
    assert made["phone"] == "+254720114220"
    assert db.query(Customer).count() == 0
    event = db.query(AuditEvent).filter_by(entity_type="company").one()
    assert (event.action, event.actor_id) == ("created", rep.id)


def test_a_name_is_used_once_whatever_the_capitals(db, rep, call):
    made = call(rep, "POST", status=201, json={"name": "Savanna Tours"})
    call(rep, "POST", status=409, json={"name": "SAVANNA tours"})
    other = call(rep, "POST", status=201, json={"name": "Baobab"})
    call(
        rep,
        "PUT",
        f"/{other['id']}?expectedVersion=1",
        status=409,
        json={"name": "savanna tours"},
    )
    # A company may change the capitals of its own name.
    call(
        rep,
        "PUT",
        f"/{made['id']}?expectedVersion=1",
        json={"name": "SAVANNA TOURS"},
    )


@pytest.mark.parametrize(
    "body",
    [{}, {"name": "  "}, {"name": "A", "email": "nope"}, {"name": "A", "currency": ""}],
)
def test_bad_input_is_refused(rep, call, body):
    call(rep, "POST", status=422, json=body)


def test_a_currency_must_be_turned_on(rep, call):
    call(rep, "POST", status=400, json={"name": "Euro Co", "currency": "EUR"})


def test_the_currency_is_locked_once_there_is_a_deal(db, rep, call):
    company = make_company(db)
    path = f"/{company.id}"
    changed = call(rep, "PUT", f"{path}?expectedVersion=1", json={"currency": "KES"})
    assert (changed["currency"], changed["currency_locked"]) == ("KES", False)
    make_deal(db, rep, company)
    call(rep, "PUT", f"{path}?expectedVersion=2", status=400, json={"currency": "USD"})
    assert call(rep, "GET", path)["currency_locked"] is True


def test_changing_a_company_leaves_its_customer_alone(db, rep, call):
    customer = make_customer(db)
    company = make_company(db, customer_id=customer.id)
    call(
        rep, "PUT", f"/{company.id}?expectedVersion=1", json={"email": "new@x.example"}
    )
    db.refresh(customer)
    assert customer.email != "new@x.example"


def test_someone_elses_change_is_not_overwritten(db, rep, call):
    company = make_company(db)
    path = f"/{company.id}?expectedVersion=1"
    call(rep, "PUT", path, json={"city": "Nairobi"})
    call(rep, "PUT", path, status=409, json={"city": "Mombasa"})


# Linking to a customer


def test_adding_a_customer_copies_what_is_left_out(db, rep, call):
    customer = make_customer(db, industry="Healthcare", city="Nakuru")
    made = call(
        rep,
        "POST",
        status=201,
        json={"customerId": str(customer.id), "city": "Nairobi"},
    )
    assert (made["name"], made["contact"], made["industry"], made["city"]) == (
        "Baraka Logistics",
        "Alice Wanjiru",
        "Healthcare",
        "Nairobi",
    )
    assert made["customer"]["customer_code"] == customer.customer_code
    assert made["status"] == "customer"
    # One company per customer.
    call(
        rep,
        "POST",
        status=409,
        json={"name": "Again", "customerId": str(customer.id)},
    )


def test_anyone_links_first_and_a_manager_changes_it(db, rep, manager, call):
    company = make_company(db)
    first, second = make_customer(db), make_customer(db, "Second")
    path = f"/{company.id}/customer"
    linked = call(rep, "PUT", path, json={"customerId": str(first.id)})
    assert linked["customer"]["id"] == str(first.id)
    call(rep, "PUT", path, status=403, json={"customerId": str(second.id)})
    call(rep, "PUT", path, status=403, json={"customerId": None})
    moved = call(manager, "PUT", path, json={"customerId": str(second.id)})
    assert moved["customer"]["id"] == str(second.id)
    assert call(manager, "PUT", path, json={"customerId": None})["customer"] is None
    actions = [
        event.action
        for event in db.query(AuditEvent)
        .filter_by(entity_type="company")
        .order_by(AuditEvent.created_at)
    ]
    assert actions[1:] == ["customer_linked"] * 2 + ["customer_unlinked"]


def test_linking_prepares_billing_in_the_currencies_being_sold(db, rep, call):
    save_settings(
        db,
        "currencies",
        currencies=[
            {"code": "KES"},
            {"code": "USD"},
            {"code": "EUR", "kesRate": "150"},
        ],
    )
    company = make_company(db, currency="EUR")
    make_deal(db, rep, company, currency="EUR")
    customer = make_customer(db)
    call(rep, "PUT", f"/{company.id}/customer", json={"customerId": str(customer.id)})
    db.refresh(customer)
    assert {p.currency for p in customer.billing_profiles} == {"KES", "USD", "EUR"}


# Status


def test_status_follows_deals_onboardings_and_the_link(db, rep, call):
    company = make_company(db)

    def status():
        return call(rep, "GET", f"/{company.id}")["status"]

    deal = make_deal(db, rep, company)
    assert status() == "prospect"
    win(db, rep, deal)
    assert status() == "onboarding"
    onboarding = db.query(Onboarding).one()
    onboardings = OnboardingService(db, current_user=rep)
    for task in onboarding.tasks:
        onboardings.update_task(onboarding.id, task.id, OnboardingTaskUpdate(done=True))
    onboardings.complete(onboarding.id)
    assert status() == "customer"
    # The deal is no longer won, and the company was never linked.
    DealService(db, current_user=rep).reopen(deal.id)
    assert status() == "prospect"


def test_list_counts_filters_and_money_per_currency(db, rep, call):
    other = make_person(db, "Joy", "Nduta")
    zebra = make_company(db, "Zebra", owner_id=rep.id, contact="Peter Otieno")
    acacia = make_company(db, "acacia", owner_id=other.id, industry="Farming")
    customer = make_company(db, customer_id=make_customer(db).id)
    make_deal(db, rep, zebra, value=100)
    make_deal(db, rep, zebra, value=200)
    make_deal(db, rep, zebra, value=5000, currency="KES")
    win(db, rep, make_deal(db, rep, acacia, value=900))

    listed = call(rep, "GET", params={"withTotal": True})
    assert [row["name"] for row in listed["items"]] == [
        "acacia",
        "Baraka Logistics",
        "Zebra",
    ]
    assert listed["metadata"]["total"] == 3
    pipeline = listed["items"][2]["open_pipeline"]
    assert [(t["currency"], float(t["value"]), t["deal_count"]) for t in pipeline] == [
        ("KES", 5000.0, 1),
        ("USD", 300.0, 2),
    ]
    won = call(rep, "GET", f"/{acacia.id}")["won"]
    assert [(t["currency"], float(t["value"])) for t in won] == [("USD", 900.0)]

    assert call(rep, "GET", "/counts") == {
        "all": 3,
        "prospect": 1,
        "customer": 1,
        "onboarding": 1,
    }

    def names(**params):
        return [row["name"] for row in call(rep, "GET", params=params)["items"]]

    assert names(status="onboarding") == ["acacia"]
    assert names(status="customer") == [customer.name]
    assert names(ownerId=str(rep.id)) == ["Zebra"]
    assert names(search="otieno") == ["Zebra"]
    assert names(search="farm") == ["acacia"]
    assert names(customerId=str(customer.customer_id)) == [customer.name]
    assert names(customerId=str(uuid4())) == []


# Deleting the customer


def test_a_customer_whose_company_has_deals_stays(db, rep):
    customer = make_customer(db)
    make_deal(db, rep, customer)
    db.commit()
    service = CustomerService(db)
    assert service.check_delete_eligibility(customer.id)["can_hard_delete"] is False
    for force in (False, True):
        with pytest.raises(BadRequestException, match="permanently delete"):
            service.delete(customer.id, hard_delete=True, force=force)


def test_a_customer_whose_company_is_empty_is_unlinked_and_deleted(db):
    customer = make_customer(db)
    company = make_company(db, customer_id=customer.id)
    CustomerService(db).delete(customer.id, hard_delete=True)
    db.expire_all()
    assert db.get(Company, company.id).customer_id is None


# Organisations and modules


def test_another_organisation_sees_and_links_nothing(db, rep, call):
    company = make_company(db)
    customer = make_customer(db)
    beta = create_organisation(db, "Beta", "beta")
    join(db, rep, beta)
    inside = {"organisation": beta.id}
    assert call(rep, "GET", **inside)["items"] == []
    assert call(rep, "GET", "/counts", **inside)["all"] == 0
    call(rep, "GET", f"/{company.id}", status=404, **inside)
    call(
        rep,
        "PUT",
        f"/{company.id}?expectedVersion=1",
        status=404,
        json={"city": "Nairobi"},
        **inside,
    )
    call(
        rep,
        "POST",
        status=404,
        json={"name": "Copy", "customerId": str(customer.id)},
        **inside,
    )
    # Names are unique inside an organisation only.
    call(rep, "POST", status=201, json={"name": company.name}, **inside)


def test_the_database_refuses_a_customer_of_another_organisation(db):
    customer = make_customer(db)
    db.commit()
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        db.add(Company(name="Sneaky", currency="KES", customer_id=customer.id))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_signing_in_is_needed(client):
    assert client.get(API).status_code == 401
