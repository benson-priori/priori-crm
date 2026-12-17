"""The dashboard against the approved spec (handoff §5.6).

Uses the hand-worked books of ``test_reports.py``: the dashboard must show what
the reports show.
"""

from decimal import Decimal as D

import pytest
from sqlalchemy import event

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.report_periods import Comparison
from app.constants.enums import UserRole
from app.modules.dashboard.schemas import KeyFigure, Performance
from app.modules.dashboard.service import DashboardService
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.settings import cache
from tests.conftest import auth_headers, create_organisation
from tests.purchase_helpers import make_expense, make_order, make_vendor, pay_vendor
from tests.sales_helpers import day, line, make_customer, make_invoice, pay
from tests.test_reports import KES, REPORTS, USD, books, period, query, user

__all__ = ["books"]  # the fixture

URL = "/api/v1/dashboard"
CURRENCIES = "/api/v1/settings/currencies"
#: Where each needs-attention item links to.
LISTS = {
    "overdue_invoices": "/api/v1/invoices",
    "invoices_due_soon": "/api/v1/invoices",
    "overdue_bills": "/api/v1/expenses",
    "bills_due_soon": "/api/v1/expenses",
    "orders_awaiting_action": "/api/v1/purchase-orders",
}


def figures(figure) -> tuple:
    return figure.amount, figure.previous_amount, figure.change_percent


def seen(client, person, organisation_id=FIRST_ORGANISATION_ID, **params) -> dict:
    response = client.get(
        URL, params=params, headers=auth_headers(person, organisation_id)
    )
    assert response.status_code == 200, response.text
    return response.json()


# Change


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("now", "before", "percent", "is_new"),
    [
        ("150", "100", 50, False),
        ("50", "150", -67, False),
        ("100.50", "100", 1, False),
        ("100", "100", 0, False),
        # Against the size of the previous value, so a smaller loss is a gain.
        ("-50", "-100", 50, False),
        ("50", "-100", 150, False),
        ("5", "0", None, True),
        ("-5", "0", None, True),
        ("0", "0", None, False),
        ("5", None, None, False),
    ],
)
def test_change_is_a_whole_percent_or_new(now, before, percent, is_new):
    figure = KeyFigure.of(D(now), None if before is None else D(before))
    assert (figure.change_percent, figure.is_new) == (percent, is_new)


@pytest.mark.no_db
def test_performance_needs_something_to_measure_against():
    assert Performance.of(D("2"), D("3")).percent == 67
    assert Performance.of(D("2"), D("0")).percent is None
    assert Performance.of(D("2"), None).percent is None


# Figures


def test_the_figures_worked_out_by_hand(db, books):
    shown = DashboardService(db).get_dashboard(period(), KES, financials=True)
    money = shown.financials
    assert figures(money.revenue) == (D("1350.00"), D("300.00"), 350)
    assert figures(money.expenses) == (D("500.00"), D("200.00"), 150)
    assert figures(money.net_profit) == (D("850.00"), D("100.00"), 750)
    assert money.net_margin.percent == 63.0
    assert figures(money.cash_balance) == (D("-48.00"), D("-200.00"), 76)
    assert (money.revenue_achieved.percent, money.expense_utilisation.percent) == (
        450,
        37,
    )

    assert figures(shown.receivables) == (D("1250.00"), D("300.00"), 317)
    assert (shown.receivables.overdue, shown.receivables.open_count) == (D("250.00"), 2)
    assert figures(shown.payables) == (D("100.00"), 0, None)
    assert shown.payables.is_new
    assert (shown.payables.overdue, shown.payables.open_count) == (D("100.00"), 1)

    collected, paid = shown.collection_performance, shown.bills_paid
    assert (collected.amount, collected.target) == (D("566.00"), D("1566.00"))
    assert (paid.amount, paid.target) == (D("464.00"), D("564.00"))
    assert (collected.percent, paid.percent) == (36, 82)


@pytest.mark.parametrize("currency", [KES, USD])
@pytest.mark.parametrize(
    "asked",
    [
        query(),
        query(-21, -11),
        query(-8, -2, compare="last_year"),
        query(compare="none"),
        {},
        {"range": "last_month"},
    ],
)
def test_money_equals_the_reports(client, db, books, currency, asked):
    admin = user(db, UserRole.ADMIN)
    headers = auth_headers(admin)
    starting = {"value": {"startingCash": {"KES": "1000.00", "USD": "7.00"}}}
    saved = client.put("/api/v1/settings/reports", json=starting, headers=headers)
    assert saved.status_code == 200, saved.text

    params = {**asked, "currency": currency}
    money = seen(client, admin, **params)["financials"]
    income, cash = (
        client.get(REPORTS[name], params=params, headers=headers).json()
        for name in ("income", "cashflow")
    )

    def same(figure, *reported, field):
        values = [row[field] for row in reported]
        expected = None if None in values else sum(map(D, values))
        found = figure[field]
        assert (None if found is None else D(found)) == expected

    for field in ("amount", "previous_amount"):
        same(money["revenue"], income["revenue"]["total"], field=field)
        same(
            money["expenses"],
            income["cost_of_sales"]["total"],
            income["operating_expenses"]["total"],
            field=field,
        )
        same(money["net_profit"], income["net_profit"], field=field)
        same(money["cash_balance"], cash["closing_cash"], field=field)
    assert money["net_margin"] == income["net_margin"]


def test_balances_equal_the_reports_and_ignore_the_period(client, db, books):
    admin = user(db, UserRole.ADMIN)
    headers = auth_headers(admin)
    sales, purchases = (
        client.get(REPORTS[name], params=query(), headers=headers).json()["metrics"]
        for name in ("sales", "purchases")
    )
    for asked in (query(), query(-400, -390), {"range": "last_year"}):
        shown = seen(client, admin, **asked)
        assert shown["receivables"]["amount"] == sales["outstanding_balance"]
        assert shown["receivables"]["overdue"] == sales["overdue_balance"]
        assert shown["payables"]["amount"] == purchases["outstanding_payables"]
        assert shown["payables"]["overdue"] == purchases["overdue_payables"]
        assert shown["attention"]["overdue_invoices"]["count"] == 1


def test_an_overpayment_never_hides_what_is_owed(db):
    customer, vendor = make_customer(db), make_vendor(db)
    pay(db, make_invoice(db, customer, sent=True, dated=-2), "150.00")
    make_invoice(db, customer, sent=True, dated=-2)
    pay_vendor(db, make_expense(db, vendor, dated=-2), "150.00")
    make_expense(db, vendor, dated=-2)
    shown = DashboardService(db).get_dashboard(period(), KES)
    assert shown.receivables.amount == shown.payables.amount == D("100.00")
    assert shown.collection_performance.percent == shown.bills_paid.percent == 50


def test_without_a_comparison_there_is_no_change(db, books):
    shown = DashboardService(db).get_dashboard(
        period(comparison=Comparison.NONE), KES, financials=True
    )
    for figure in (shown.receivables, shown.payables, shown.financials.revenue):
        assert figures(figure)[1:] == (None, None)
        assert not figure.is_new
    assert shown.financials.revenue_achieved.percent is None


def test_an_empty_organisation_is_all_clear(client, db):
    shown = seen(client, user(db, UserRole.ADMIN))
    assert shown["period"]["range"] == "this_year"
    assert all(item["count"] == 0 for item in shown["attention"].values())
    for name in ("revenue", "expenses", "net_profit", "cash_balance"):
        figure = shown["financials"][name]
        assert D(figure["amount"]) == 0
        assert (figure["change_percent"], figure["is_new"]) == (None, False)
    for name in ("collection_performance", "bills_paid"):
        assert shown[name]["percent"] is None


# Needs attention


@pytest.fixture
def documents(db):
    """Invoices, bills and orders in every state, and some in dollars."""
    customer, american = make_customer(db), make_customer(db, currency=USD)
    vendor, dollars = make_vendor(db), make_vendor(db, currency=USD)
    for due in (-1, 0, 14, 15):
        make_invoice(db, customer, sent=True, dated=-20, due=due)
        make_expense(db, vendor, dated=-20, due=due)
    for due in (-3, 5):
        pay(db, make_invoice(db, customer, sent=True, dated=-20, due=due), "40.00")
        pay_vendor(db, make_expense(db, vendor, dated=-20, due=due), "40.00")
        pay(db, make_invoice(db, customer, sent=True, dated=-20, due=due), "100.00")
        pay_vendor(db, make_expense(db, vendor, dated=-20, due=due), "100.00")
    make_invoice(db, customer, dated=-20, due=-1)
    make_invoice(db, american, sent=True, dated=-20, due=-1, currency=USD)
    make_expense(db, dollars, dated=-20, due=3, currency=USD)
    for status in (
        "draft",
        "pending",
        "approved",
        "sent",
        "partial",
        "received",
        "canceled",
    ):
        make_order(db, vendor, status)
    make_order(db, dollars, "sent", currency=USD)


def test_every_count_matches_the_list_it_opens(client, db, documents):
    member = user(db, UserRole.MEMBER)
    headers = auth_headers(member)
    expected = {
        KES: {
            "overdue_invoices": (2, D("160.00")),
            "overdue_bills": (2, D("160.00")),
            "invoices_due_soon": (3, D("260.00")),
            "bills_due_soon": (3, D("260.00")),
            "orders_awaiting_action": (4, D("400.00")),
        },
        USD: {
            "overdue_invoices": (1, D("100.00")),
            "overdue_bills": (0, 0),
            "invoices_due_soon": (0, 0),
            "bills_due_soon": (1, D("100.00")),
            "orders_awaiting_action": (1, D("100.00")),
        },
    }
    for currency, items in expected.items():
        attention = seen(client, member, currency=currency)["attention"]
        assert {
            name: (item["count"], D(item["amount"])) for name, item in attention.items()
        } == items
        for name, item in attention.items():
            params = {"statuses": item["statuses"], "currency": currency}
            listed = client.get(
                LISTS[name],
                params={
                    **params,
                    **({"dueDateTo": due} if (due := item["due_date_to"]) else {}),
                    "withTotal": True,
                    "per_page": 100,
                },
                headers=headers,
            ).json()
            assert listed["metadata"]["total"] == item["count"], name
            owed = "total" if "order" in name else "balance_due"
            assert sum(D(row[owed]) for row in listed["items"]) == D(item["amount"])
            if len(item["statuses"]) == 1:
                tabs = client.get(
                    f"{LISTS[name]}/counts",
                    params={"currency": currency},
                    headers=headers,
                ).json()
                assert tabs[item["statuses"][0]] == item["count"]


def test_lists_filter_by_currency_and_several_statuses(client, db, documents):
    headers = auth_headers(user(db, UserRole.MEMBER))
    for url, both in (
        ("/api/v1/invoices", ["paid", "draft"]),
        ("/api/v1/expenses", ["paid", "partial"]),
        ("/api/v1/purchase-orders", ["draft", "canceled"]),
    ):
        found = client.get(
            url, params={"statuses": both, "per_page": 100}, headers=headers
        ).json()["items"]
        assert {row["status"] for row in found} == set(both), url
        # ``statuses`` wins over ``status``; one status still works alone.
        first = client.get(
            url, params={"statuses": both[:1], "status": both[1]}, headers=headers
        ).json()["items"]
        assert {row["status"] for row in first} == set(both[:1]), url
        alone = client.get(url, params={"status": both[1]}, headers=headers).json()
        assert {row["status"] for row in alone["items"]} == set(both[1:]), url

        dollars = client.get(url, params={"currency": "USD"}, headers=headers).json()
        assert [row["currency"] for row in dollars["items"]] == ["USD"], url
        tabs = client.get(
            f"{url}/counts", params={"currency": "USD"}, headers=headers
        ).json()
        assert tabs["all"] == 1, url
        for wrong in ({"statuses": "never"}, {"currency": "shillings"}):
            assert client.get(url, params=wrong, headers=headers).status_code == 422


# Who sees what


def test_members_see_no_report_figures(client, db, books):
    assert client.get(URL).status_code == 401
    people = [user(db, role) for role in (UserRole.MANAGER, UserRole.ADMIN)]
    member = seen(client, user(db, UserRole.MEMBER), **query())
    assert member["financials"] is None
    for person in people:
        shown = seen(client, person, **query())
        assert D(shown["financials"]["net_profit"]["amount"]) == D("850.00")
        # Everything else is the same for all.
        assert {**shown, "financials": None} == member


def test_only_views_with_report_figures_are_audited(client, db, books):
    def recorded():
        return (
            db.query(AuditEvent)
            .filter(AuditEvent.entity_type == "financial_report")
            .all()
        )

    manager = user(db, UserRole.MANAGER)
    seen(client, user(db, UserRole.MEMBER), **query())
    assert recorded() == []
    seen(client, manager, **query(currency="USD"))
    (event_,) = recorded()
    assert (event_.actor_id, event_.action) == (manager.id, "report_view")
    assert event_.after["report_type"] == "dashboard"
    assert event_.after["success"] is True
    assert event_.after["currency"] == "USD"
    assert event_.after["period"]["date_from"] == day(-10).isoformat()


def test_nothing_is_served_when_the_audit_cannot_be_written(
    client, db, books, monkeypatch
):
    def broken(*_args, **_kwargs):
        raise RuntimeError("no audit")

    monkeypatch.setattr("app.modules.reports.audit.record_audit_event", broken)
    manager = auth_headers(user(db, UserRole.MANAGER))
    with pytest.raises(RuntimeError, match="no audit"):
        client.get(URL, headers=manager)


def test_periods_are_checked_like_the_reports(client, db):
    headers = auth_headers(user(db, UserRole.MEMBER))
    for wrong in ({"range": "custom"}, {"dateFrom": "2026-01-01"}, query(0, -5)):
        assert client.get(URL, params=wrong, headers=headers).status_code == 400


# Currencies and organisations


def test_any_currency_the_organisation_set_up(client, db):
    admin = user(db, UserRole.ADMIN)

    def set_up(enabled: bool):
        euro = {"code": "EUR", "kesRate": "140", "enabled": enabled}
        saved = client.put(
            CURRENCIES,
            json={"value": {"currencies": [{"code": "KES"}, {"code": "USD"}, euro]}},
            headers=auth_headers(admin),
        )
        assert saved.status_code == 200, saved.text
        cache.load(db)

    with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
        set_up(True)
        make_invoice(
            db,
            make_customer(db, currency="EUR"),
            sent=True,
            dated=-3,
            due=2,
            currency="EUR",
            lines=[line("80.00")],
        )
        # Turned off, what exists can still be looked at.
        set_up(False)
    euros = seen(client, admin, **query(currency="EUR"))
    assert euros["currency"] == "EUR"
    assert D(euros["financials"]["revenue"]["amount"]) == D("80.00")
    assert euros["financials"]["revenue"]["is_new"] is True
    assert D(euros["receivables"]["amount"]) == D("80.00")
    assert euros["attention"]["invoices_due_soon"]["count"] == 1
    assert D(seen(client, admin, **query())["receivables"]["amount"]) == 0
    unknown = client.get(URL, params={"currency": "GBP"}, headers=auth_headers(admin))
    assert unknown.status_code == 422


def test_another_organisation_sees_none_of_it(client, db, books, documents):
    other = create_organisation(db, "Other Ltd", "other")
    admin = user(db, UserRole.ADMIN)
    db.add(
        OrganisationMembership(
            owner_profile_id=other.id,
            user_id=admin.id,
            role=UserRole.ADMIN.value,
            status="active",
        )
    )
    db.commit()
    shown = seen(client, admin, other.id, **query())
    assert D(shown["receivables"]["amount"]) == D(shown["payables"]["amount"]) == 0
    assert all(item["count"] == 0 for item in shown["attention"].values())
    for name in ("revenue", "expenses", "net_profit", "cash_balance"):
        assert D(shown["financials"][name]["amount"]) == 0
    ours = seen(client, admin, **query())
    assert D(ours["receivables"]["amount"]) > 0


# Cost


def test_the_number_of_queries_does_not_grow(db, books):
    def queries(**options) -> int:
        statements = []
        db.commit()  # each request starts its own transaction

        def record(_conn, _cursor, statement, *_rest):
            statements.append(statement)

        event.listen(db.bind, "before_cursor_execute", record)
        try:
            DashboardService(db).get_dashboard(period(), KES, **options)
        finally:
            event.remove(db.bind, "before_cursor_execute", record)
        return len(statements)

    before = queries(), queries(financials=True)
    for _ in range(3):
        make_invoice(db, make_customer(db), sent=True, dated=-1)
        make_expense(db, make_vendor(db), dated=-1)
    assert (queries(), queries(financials=True)) == before
    assert before[0] <= 12
    assert before[1] <= 20
