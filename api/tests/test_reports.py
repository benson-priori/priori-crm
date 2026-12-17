"""The five reports against the approved spec (handoff §5 and §6).

One small set of books (``books``) is worked out by hand here, so every report
can be checked against the same documents.
"""

import io
from datetime import date
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.pagination import PaginationParams
from app.common.report_periods import Comparison
from app.common.security import hash_password
from app.constants.enums import (
    Currency,
    DiscountType,
    PurchaseCategory,
    TaxType,
    UserRole,
)
from app.lib.config import settings
from app.modules.auth.models import User
from app.modules.invoices.service import InvoiceService
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.reports.documents import ReportRequest, sales_report
from app.modules.reports.service import ReportsService
from app.modules.settings import cache
from app.modules.statements.schemas import IncomeSection, RangePreset, ReportPeriod
from app.modules.statements.service import StatementsService
from tests.conftest import auth_headers, create_organisation
from tests.purchase_helpers import (
    bill,
    expenses,
    make_expense,
    make_order,
    make_vendor,
    pay_vendor,
    receive,
)
from tests.sales_helpers import day, line, make_customer, make_invoice, pay

KES, USD = Currency.KES, Currency.USD
PAGE = PaginationParams(page=1, per_page=50)
REPORTS = {
    "income": "/api/v1/statements/income-statement",
    "cashflow": "/api/v1/statements/cashflow",
    "sales": "/api/v1/reports/sales",
    "purchases": "/api/v1/reports/purchases",
    "vat": "/api/v1/reports/taxes",
}
AGED = {
    "receivables": "/api/v1/reports/aged-receivables",
    "payables": "/api/v1/reports/aged-payables",
}


def period(start=-10, end=0, comparison=Comparison.PREVIOUS) -> ReportPeriod:
    """Days counted from today; compared with the same number of days before."""
    return ReportPeriod.resolve(RangePreset.CUSTOM, day(start), day(end), comparison)


def query(start=-10, end=0, **values) -> dict:
    return {
        "range": "custom",
        "dateFrom": day(start).isoformat(),
        "dateTo": day(end).isoformat(),
        **values,
    }


def named(name: str, price: str, tax_type=TaxType.NO_TAX) -> dict:
    return line(price, tax_type=tax_type) | {"item_name": name}


def user(db, role: UserRole, email: str | None = None) -> User:
    person = User(
        email=email or f"{role.value}@example.com",
        password_hash=hash_password("Sup3r!Secret"),
        first_name="Report",
        last_name="Reader",
        role=role.value,
    )
    db.add(person)
    db.commit()
    return person


def amounts(section) -> dict[str, D]:
    return {row.label: row.amount for row in section.lines}


def before(section) -> dict[str, D]:
    return {row.label: row.previous_amount for row in section.lines}


@pytest.fixture
def books(db):
    """This period (the last 11 days) and the 11 days before it."""
    acme, beta = make_customer(db, "Acme"), make_customer(db, "Beta")
    sale = make_invoice(
        db,
        acme,
        sent=True,
        dated=-5,
        lines=[
            named("Licences", "1000.00", TaxType.VAT_16),
            named("Support", "500.00", TaxType.VAT_16),
        ],
        discount_type=DiscountType.PERCENTAGE,
        discount_percentage=D("10"),
    )
    pay(db, sale, "566.00", dated=-2)
    old = make_invoice(
        db, beta, sent=True, dated=-15, due=-8, lines=[named("Support", "300.00")]
    )
    pay(db, old, "50.00", dated=-1)
    make_invoice(db, acme, dated=-4, lines=[named("Draft", "9000.00")])
    make_invoice(
        db,
        make_customer(db, "Gamma", currency=USD),
        sent=True,
        dated=-4,
        currency=USD,
        lines=[named("Consulting", "100.00", TaxType.VAT_16)],
    )

    maker, airline = make_vendor(db, "Maker"), make_vendor(db, "Airline")
    laptop = make_expense(
        db,
        maker,
        dated=-4,
        category=PurchaseCategory.HARDWARE,
        lines=[line("400.00", tax_type=TaxType.VAT_16)],
    )
    pay_vendor(db, laptop, "464.00", dated=-3)
    make_expense(db, airline, dated=-3, due=-1, category=PurchaseCategory.OTHER)
    earlier = make_expense(
        db,
        maker,
        dated=-15,
        category=PurchaseCategory.SOFTWARE_LICENCES,
        lines=[line("200.00")],
    )
    pay_vendor(db, earlier, "200.00", dated=-12)
    return {"acme": acme, "beta": beta, "maker": maker, "sale": sale, "old": old}


# Periods and comparisons


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("start", "end", "comparison", "expected"),
    [
        # Whole months are compared with whole months.
        ((2026, 3, 1), (2026, 3, 31), "previous", ((2026, 2, 1), (2026, 2, 28))),
        ((2026, 1, 1), (2026, 3, 31), "previous", ((2025, 10, 1), (2025, 12, 31))),
        # Other windows with the same number of days before.
        ((2026, 3, 5), (2026, 3, 14), "previous", ((2026, 2, 23), (2026, 3, 4))),
        ((2026, 3, 5), (2026, 3, 14), "last_year", ((2025, 3, 5), (2025, 3, 14))),
        # A leap February, both ways.
        ((2024, 2, 1), (2024, 2, 29), "last_year", ((2023, 2, 1), (2023, 2, 28))),
        ((2025, 2, 1), (2025, 2, 28), "last_year", ((2024, 2, 1), (2024, 2, 29))),
        ((2026, 3, 5), (2026, 3, 14), "none", None),
    ],
)
def test_what_a_period_is_compared_with(start, end, comparison, expected):
    resolved = ReportPeriod.resolve(
        RangePreset.CUSTOM, date(*start), date(*end), Comparison(comparison)
    )
    assert resolved.compare_window == (
        None if expected is None else (date(*expected[0]), date(*expected[1]))
    )
    assert (resolved.compare_label is None) == (expected is None)


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("preset", "start", "end"),
    [
        ("this_month", (2026, 5, 1), (2026, 5, 20)),
        ("last_month", (2026, 4, 1), (2026, 4, 30)),
        ("this_quarter", (2026, 4, 1), (2026, 5, 20)),
        ("last_quarter", (2026, 1, 1), (2026, 3, 31)),
        ("this_year", (2026, 1, 1), (2026, 5, 20)),
        ("last_year", (2025, 1, 1), (2025, 12, 31)),
        ("last_12_months", (2025, 5, 21), (2026, 5, 20)),
    ],
)
def test_period_presets(preset, start, end):
    resolved = ReportPeriod.resolve(RangePreset(preset), today=date(2026, 5, 20))
    assert resolved.window == (date(*start), date(*end))


def test_every_report_takes_the_same_period_and_comparison(client, db, books):
    headers = auth_headers(user(db, UserRole.ADMIN))
    for url in REPORTS.values():
        body = client.get(url, headers=headers).json()["period"]
        assert (body["range"], body["comparison"]) == ("this_year", "previous")
        none = client.get(url, params=query(compare="none"), headers=headers).json()
        assert none["period"]["compare_from"] is None
        assert none.get("comparison") is None
        for wrong in (
            {"range": "custom"},
            {"dateFrom": "2026-01-01"},
            query(0, -5),
            query(-2000, 0),
        ):
            assert client.get(url, params=wrong, headers=headers).status_code == 400
        wrong = client.get(url, params={"compare": "never"}, headers=headers)
        assert wrong.status_code == 422


# Income statement


def test_income_statement_is_accrual_after_discounts_and_before_vat(db, books):
    report = StatementsService(db).get_income_statement(period(), KES)
    assert amounts(report.revenue) == {"Licences": D("900.00"), "Support": D("450.00")}
    assert before(report.revenue) == {"Licences": 0, "Support": D("300.00")}
    # Software was only bought in the period before: its line is still shown.
    assert amounts(report.cost_of_sales) == {
        "Hardware": D("400.00"),
        "Software & licences": 0,
    }
    assert amounts(report.operating_expenses) == {"Other": D("100.00")}
    assert (report.gross_profit.amount, report.gross_profit.previous_amount) == (
        D("950.00"),
        D("100.00"),
    )
    assert (report.net_profit.amount, report.net_profit.previous_amount) == (
        D("850.00"),
        D("100.00"),
    )
    assert (report.gross_margin.percent, report.net_margin.percent) == (70.4, 63.0)
    for section in (report.revenue, report.cost_of_sales, report.operating_expenses):
        assert section.total.amount == sum(row.amount for row in section.lines)

    overview = StatementsService(db).get_overview(period(), KES)
    assert overview.total_revenue == report.revenue.total
    assert overview.total_expenses.amount == D("500.00")
    assert overview.net_profit == report.net_profit


def test_cost_of_sales_categories_are_a_setting(client, db, books):
    admin = user(db, UserRole.ADMIN)
    saved = client.put(
        "/api/v1/settings/reports",
        json={"value": {"costOfSalesCategories": ["Other"]}},
        headers=auth_headers(admin),
    )
    assert saved.status_code == 200, saved.text
    body = client.get(
        REPORTS["income"], params=query(), headers=auth_headers(admin)
    ).json()
    assert [row["label"] for row in body["cost_of_sales"]["lines"]] == ["Other"]
    assert D(body["gross_profit"]["amount"]) == D("1250.00")
    assert D(body["net_profit"]["amount"]) == D("850.00")


def test_discount_rounding_never_loses_a_cent(db):
    customer = make_customer(db)
    invoice = make_invoice(
        db,
        customer,
        sent=True,
        dated=-1,
        lines=[named(name, "33.33", TaxType.VAT_16) for name in "ABC"],
        discount_type=DiscountType.PERCENTAGE,
        discount_percentage=D("7.77"),
    )
    net = invoice.total_due - invoice.tax_total
    report = StatementsService(db).get_income_statement(period(), KES)
    assert sum(amounts(report.revenue).values()) == net
    sales = ReportsService(db).get_sales_summary(period(), KES)
    assert sum(row.net_revenue for row in sales.items) == net
    assert sales.metrics.net_revenue == net


def test_income_transactions_add_up_to_their_lines(db, books):
    service = StatementsService(db)
    report = service.get_income_statement(period(), KES)

    def listed(**filters):
        return service.list_income_transactions(period(), KES, PAGE, **filters).items

    for section, shown in (
        (IncomeSection.REVENUE, report.revenue),
        (IncomeSection.COST_OF_SALES, report.cost_of_sales),
        (IncomeSection.OPERATING_EXPENSES, report.operating_expenses),
    ):
        rows = listed(section=section)
        assert sum(row.amount for row in rows) == shown.total.amount
    assert [row.amount for row in listed(line="Support")] == [D("450.00")]
    assert {row.party_name for row in listed(search="acm")} == {"Acme"}


# Cashflow


def test_cashflow_counts_payments_on_their_own_date(client, db, books):
    admin = user(db, UserRole.ADMIN)
    saved = client.put(
        "/api/v1/settings/reports",
        json={"value": {"startingCash": {"KES": "1000.00"}}},
        headers=auth_headers(admin),
    )
    assert saved.status_code == 200, saved.text
    with tenancy.organisation_scope(FIRST_ORGANISATION_ID, db):
        cache.load(db)
        _check_cashflow(StatementsService(db))


def _check_cashflow(service: StatementsService) -> None:
    report = service.get_cashflow(period(), KES)
    assert (report.opening_cash.amount, report.closing_cash.amount) == (
        D("800.00"),
        D("952.00"),
    )
    assert amounts(report.cash_in) == {"Acme": D("566.00"), "Beta": D("50.00")}
    assert amounts(report.cash_out) == {
        "Hardware": D("464.00"),
        "Software & licences": 0,
    }
    # The comparison closes with what this period opens with.
    assert report.closing_cash.previous_amount == report.opening_cash.amount
    assert sum(bucket.cash_in for bucket in report.buckets) == D("616.00")

    rows = service.list_cash_transactions(period(), KES, PAGE).items
    assert [(row.direction, row.amount) for row in rows] == [
        ("in", D("50.00")),
        ("in", D("566.00")),
        ("out", D("-464.00")),
    ]
    assert sum(row.amount for row in rows) == report.net_cashflow.amount
    counts = service.get_cashflow_counts(period(), KES)
    assert (counts.all, counts.cash_in, counts.cash_out) == (3, 2, 1)
    acme = report.cash_in.lines[0]
    drilled = service.list_cash_transactions(period(), KES, PAGE, group=acme.key)
    assert [row.amount for row in drilled.items] == [D("566.00")]


# Sales


def test_sales_report(db, books):
    service = ReportsService(db)
    report = service.get_sales_summary(period(), KES)
    metrics = report.metrics
    assert (
        metrics.subtotal,
        metrics.discount_total,
        metrics.net_revenue,
        metrics.tax_collected,
        metrics.total_invoiced,
    ) == (D("1500"), D("150"), D("1350"), D("216"), D("1566"))
    assert (metrics.invoice_count, metrics.collected) == (1, D("616.00"))
    # The unpaid invoice of the period before is still owed, and late.
    assert (
        metrics.outstanding_balance,
        metrics.overdue_balance,
        metrics.overdue_count,
    ) == (D("1250.00"), D("250.00"), 1)
    assert report.comparison.net_revenue == D("300.00")
    assert report.comparison.outstanding_balance == D("300.00")
    assert report.changes["net_revenue"] == 350.0
    assert report.changes["discount_total"] is None
    assert [
        (row.customer_name, row.invoiced, row.collected, row.outstanding, row.overdue)
        for row in report.customers
    ] == [
        ("Acme", D("1566.00"), D("566.00"), D("1000.00"), 0),
        ("Beta", 0, D("50.00"), D("250.00"), D("250.00")),
    ]
    assert sum(bucket.billed for bucket in report.buckets) == metrics.total_invoiced

    only_beta = service.get_sales_summary(period(), KES, customer_id=books["beta"].id)
    assert only_beta.metrics.outstanding_balance == D("250.00")
    assert only_beta.metrics.net_revenue == 0


def test_balances_are_as_at_the_period_end(db, books):
    """A payment made later does not change an earlier period's balances."""
    service = ReportsService(db)
    ended = period(-21, -11)
    (row,) = service.list_sales_ledger(ended, KES, PAGE).items
    assert (row.status, row.amount_paid, row.balance_due) == ("sent", 0, D("300.00"))
    assert service.get_sales_summary(ended, KES).metrics.overdue_balance == 0
    (row,) = service.list_sales_ledger(period(-21, -8), KES, PAGE).items
    assert row.status == "sent"
    (row,) = service.list_sales_ledger(period(-21, -7), KES, PAGE).items
    assert row.status == "overdue"
    # A period that ends in the future is worked out as of today.
    later = service.get_sales_summary(period(-10, 60), KES).metrics
    assert later.overdue_balance == D("250.00")

    counts = service.get_sales_status_counts(period(), KES)
    assert (counts.all, counts.partial, counts.sent) == (1, 1, 0)
    assert service.list_sales_ledger(period(), KES, PAGE, status="paid").items == []


def test_credit_never_hides_what_is_owed(db):
    customer = make_customer(db)
    over = make_invoice(db, customer, sent=True, dated=-3)
    make_invoice(db, customer, sent=True, dated=-3)
    pay(db, over, "100.00", dated=-2)
    # Overpaid: only history can look like this.
    over.payments[0].amount = D("130.00")
    db.commit()
    metrics = ReportsService(db).get_sales_summary(period(), KES).metrics
    assert (metrics.outstanding_balance, metrics.customer_credit) == (
        D("100.00"),
        D("30.00"),
    )


# Purchases


def test_purchases_report_keeps_orders_apart_from_spend(db, books):
    vendor = books["maker"]
    units = [line("100.00", "10")]
    make_order(db, vendor, "draft", lines=units)
    make_order(db, vendor, "canceled", lines=units)
    make_order(db, vendor, "pending", lines=units)
    order = make_order(db, vendor, "sent", lines=units)
    receive(db, order, 4)
    bill(db, order)

    service = ReportsService(db)
    report = service.get_purchases_summary(period(), KES)
    metrics = report.metrics
    assert (metrics.total_expenses, metrics.actual_spend) == (D("964"), D("900"))
    assert (metrics.input_vat_estimate, metrics.paid) == (D("64"), D("464"))
    assert (metrics.outstanding_payables, metrics.overdue_payables) == (
        D("500.00"),
        D("100.00"),
    )
    assert (
        metrics.po_count,
        metrics.po_ordered,
        metrics.po_billed,
        metrics.po_not_yet_billed,
    ) == (2, D("2000.00"), D("400.00"), D("1600.00"))
    for column, total in (("net", D("900")), ("total", D("964"))):
        assert sum(getattr(row, column) for row in report.categories) == total
    assert sum(row.billed for row in report.vendors) == metrics.total_expenses
    assert report.comparison.actual_spend == D("200.00")

    rows = service.list_purchases_ledger(period(), KES, PAGE).items
    assert sum(row.amount for row in rows) == metrics.total_expenses
    assert order.po_reference in {row.po_reference for row in rows}
    orders = service.list_purchase_orders(period(), KES, PAGE).items
    assert sorted(row.not_yet_billed for row in orders) == [D("600"), D("1000")]
    counts = service.get_purchases_status_counts(period(), KES)
    assert (counts.all, counts.pending, counts.paid, counts.overdue) == (3, 1, 1, 1)


def test_ledgers_filter_by_the_statuses_they_show(client, db, books):
    headers = auth_headers(user(db, UserRole.ADMIN))
    for name, shown in (
        ("sales", {"sent": 0, "partial": 1, "paid": 0, "overdue": 0}),
        ("purchases", {"pending": 0, "partial": 0, "paid": 1, "overdue": 1}),
    ):
        for status, expected in shown.items():
            found = client.get(
                f"{REPORTS[name]}/ledger",
                params=query(status=status),
                headers=headers,
            ).json()
            assert [row["status"] for row in found["items"]] == [status] * expected
        counts = client.get(
            f"{REPORTS[name]}/counts", params=query(), headers=headers
        ).json()
        assert counts == shown | {"all": sum(shown.values())}


# VAT


def test_vat_report_converts_foreign_documents_to_shillings(db, books):
    service = ReportsService(db)
    rate = cache.current().money.kes_per_usd
    report = service.get_tax_report(period(), KES)
    metrics = report.metrics
    assert metrics.vat_collected == D("216") + round(16 * rate, 2)
    assert metrics.taxable_sales == D("1350") + round(100 * rate, 2)
    assert (metrics.input_vat_estimate, metrics.taxable_purchases) == (64, 400)
    assert metrics.net_vat_estimate == metrics.vat_collected - 64
    assert report.conversion.model_dump() == {
        "currencies": ["USD"],
        "converted_document_count": 1,
        "estimated_document_count": 1,
        "settings_rates": {"USD": rate},
    }

    # Its own rate takes over, and the estimate is gone.
    (foreign,) = service.list_tax_transactions(
        period(), KES, PAGE, estimated_only=True
    ).items
    invoices = InvoiceService(db, current_user=User(role=UserRole.ADMIN))
    invoice = invoices.get_by_id(foreign.document_id)
    invoices.set_exchange_rate(invoice.id, D("150"), invoice.version)
    report = service.get_tax_report(period(), KES)
    assert report.metrics.vat_collected == D("2616.00")
    assert report.conversion.converted_document_count == 1
    assert report.conversion.estimated_document_count == 0
    rows = service.list_tax_transactions(period(), KES, PAGE).items
    assert (
        sum(
            row.tax_amount * (1 if row.document_type == "invoice" else -1)
            for row in rows
        )
        == report.metrics.net_vat_estimate
    )

    # In dollars it is only the dollar document, unconverted.
    dollars = service.get_tax_report(period(), USD)
    assert dollars.metrics.vat_collected == D("16.00")
    assert dollars.conversion.converted_document_count == 0


def test_an_exchange_rate_is_for_foreign_documents_only(client, db, books):
    headers = auth_headers(user(db, UserRole.ADMIN))
    sale = books["sale"]
    url = f"/api/v1/invoices/{sale.id}/exchange-rate"
    refused = client.put(
        url,
        params={"expectedVersion": sale.version},
        json={"exchangeRate": "129.5"},
        headers=headers,
    )
    assert refused.status_code == 400

    vendor = make_vendor(db, currency="USD")
    expense = make_expense(
        db, vendor, dated=-1, currency=USD, exchange_rate=D("128.125")
    )
    assert expense.exchange_rate == D("128.125")
    expenses(db).set_exchange_rate(expense.id, None, expense.version)
    assert expense.exchange_rate is None


def test_vat_transactions_add_up_to_a_tax_types_row(client, db, books):
    make_invoice(
        db,
        books["acme"],
        sent=True,
        dated=-2,
        lines=[named("Taxed", "100.00", TaxType.VAT_16), named("Free", "40.00")],
    )
    headers = auth_headers(user(db, UserRole.ADMIN))
    report = client.get(REPORTS["vat"], params=query(), headers=headers).json()
    for rows, source in (
        (report["sales_by_tax_type"], "invoice"),
        (report["purchases_by_tax_type"], "expense"),
    ):
        assert len(rows) > 1
        for row in rows:
            wanted = {"source": source, "taxType": row["tax_type"]}
            if row["tax_rate"] is not None:
                wanted["taxRate"] = row["tax_rate"]
            items = client.get(
                f"{REPORTS['vat']}/transactions",
                params=query(**wanted),
                headers=headers,
            ).json()["items"]
            assert sum(D(item["net"]) for item in items) == D(row["taxable_value"])
            assert sum(D(item["tax_amount"]) for item in items) == D(row["tax_amount"])


# Ageing


def test_ageing_agrees_with_its_documents_and_files(client, db, books):
    make_invoice(db, books["beta"], sent=True, dated=-80, due=-65)
    headers = auth_headers(user(db, UserRole.MANAGER))

    def get(url, **params):
        response = client.get(url, params=params, headers=headers)
        assert response.status_code == 200, response.text
        return response

    owed = get(AGED["receivables"]).json()
    assert {name: D(value) for name, value in owed["totals"].items()} == {
        "current": 1000,
        "days_1_30": 250,
        "days_31_60": 0,
        "days_61_90": 100,
        "days_90_plus": 0,
        "total": 1350,
    }
    assert [row["customer_name"] for row in owed["customers"]] == ["Acme", "Beta"]
    detail = get(f"{AGED['receivables']}/detail").json()["items"]
    assert [(row["bucket"], row["days_overdue"]) for row in detail][:2] == [
        ("61_90", 65),
        ("1_30", 8),
    ]
    assert sum(D(row["balance_due"]) for row in detail) == 1350

    beta = {"customerId": str(books["beta"].id)}
    assert D(get(AGED["receivables"], **beta).json()["totals"]["total"]) == 350
    assert len(get(f"{AGED['receivables']}/detail", **beta).json()["items"]) == 2
    nobody = get(AGED["payables"], vendorId=str(books["maker"].id)).json()
    assert (D(nobody["totals"]["total"]), nobody["vendors"]) == (0, [])

    for side, (name, total) in {
        "receivables": ("Acme", 1350),
        "payables": ("Airline", 100),
    }.items():
        excel = get(f"{AGED[side]}/export")
        assert (
            f"aged-{side}-KES-{day(0)}.xlsx" in (excel.headers["content-disposition"])
        )
        found = sheets(excel.content)
        assert labelled(found["Summary"], "Total owed")[1] == total
        assert labelled(found["Transactions"], "Total")[7] == total
        text = pdf_text(get(f"{AGED[side]}/pdf").content)
        for wanted in (f"Aged {side}", "As at", name, f"{total:,}.00"):
            assert wanted in text, (side, wanted)
    beta_text = pdf_text(get(f"{AGED['receivables']}/pdf", **beta).content)
    assert "Beta" in beta_text
    assert "Acme" not in beta_text


# Currencies, access and organisations


def test_currencies_are_never_mixed(db, books):
    statements, reports = StatementsService(db), ReportsService(db)
    income = statements.get_income_statement(period(), USD)
    assert amounts(income.revenue) == {"Consulting": D("100.00")}
    assert income.net_profit.amount == D("100.00")
    assert statements.get_cashflow(period(), USD).closing_cash.amount == 0
    sales = reports.get_sales_summary(period(), USD).metrics
    assert (sales.total_invoiced, sales.outstanding_balance) == (116, 116)
    assert reports.get_purchases_summary(period(), USD).metrics.total_expenses == 0


def test_reports_are_for_managers_and_admins_and_audited(client, db, books):
    member = auth_headers(user(db, UserRole.MEMBER))
    manager = auth_headers(user(db, UserRole.MANAGER))
    more = (
        "/api/v1/statements/overview",
        f"{REPORTS['income']}/transactions",
        f"{REPORTS['cashflow']}/transactions",
        f"{REPORTS['cashflow']}/counts",
        f"{REPORTS['sales']}/ledger",
        f"{REPORTS['sales']}/counts",
        f"{REPORTS['purchases']}/ledger",
        f"{REPORTS['purchases']}/counts",
        f"{REPORTS['purchases']}/orders",
        f"{REPORTS['vat']}/transactions",
    )
    reports = (*REPORTS.values(), *AGED.values())
    details = [f"{url}/detail" for url in AGED.values()]
    files = [f"{url}/{kind}" for url in reports for kind in ("pdf", "export")]
    for url in (*reports, *details, *more, *files):
        assert client.get(url).status_code == 401, url
        assert client.get(url, headers=member).status_code == 403, url
        assert client.get(url, headers=manager).status_code == 200, url

    events = db.query(AuditEvent).filter(
        AuditEvent.entity_type == "financial_report",
        AuditEvent.action == "report_export",
    )
    served = [event.after for event in events if event.after["success"]]
    assert len(served) == len(files)
    assert {row["report_type"] for row in served} == {
        "income_statement",
        "cashflow",
        "sales",
        "purchases",
        "vat_reconciliation_estimate",
        "aged_receivables",
        "aged_payables",
    }
    assert all(row["export_metrics"]["exported_data_row_count"] for row in served)


def test_another_organisation_sees_none_of_it(client, db, books):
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
    headers = auth_headers(admin, other.id)

    def get(url, **extra):
        return client.get(url, params=query(**extra), headers=headers)

    income = get(REPORTS["income"]).json()
    assert income["revenue"]["lines"] == income["cost_of_sales"]["lines"] == []
    cash = get(REPORTS["cashflow"]).json()
    assert D(cash["closing_cash"]["amount"]) == 0
    assert get(REPORTS["sales"]).json()["customers"] == []
    assert get(REPORTS["purchases"]).json()["vendors"] == []
    assert get(REPORTS["vat"]).json()["sales_by_tax_type"] == []
    for url in (
        f"{REPORTS['income']}/transactions",
        f"{REPORTS['cashflow']}/transactions",
        f"{REPORTS['sales']}/ledger",
        f"{REPORTS['purchases']}/ledger",
        f"{REPORTS['vat']}/transactions",
    ):
        assert get(url).json()["items"] == [], url
    named_customer = get(f"{REPORTS['sales']}/export", customerId=books["acme"].id)
    assert named_customer.status_code == 404


# PDF and Excel


def sheets(content: bytes) -> dict[str, list[tuple]]:
    book = load_workbook(io.BytesIO(content))
    return {sheet.title: list(sheet.values) for sheet in book.worksheets}


def labelled(rows: list[tuple], label: str) -> tuple:
    """The first row that starts with ``label``."""
    return next(row for row in rows if row and row[0] == label)


def pdf_text(content: bytes) -> str:
    pages = PdfReader(io.BytesIO(content)).pages
    return " ".join(" ".join(page.extract_text() for page in pages).split())


def test_excel_files_hold_the_summary_and_the_transactions(client, db, books):
    headers = auth_headers(user(db, UserRole.ADMIN))

    def export(name: str) -> dict[str, list[tuple]]:
        response = client.get(
            f"{REPORTS[name]}/export", params=query(), headers=headers
        )
        assert response.status_code == 200, response.text
        assert (
            f"KES-{day(-10)}-{day(0)}.xlsx" in response.headers["content-disposition"]
        )
        found = sheets(response.content)
        assert list(found) == ["Summary", "Transactions"]
        return found

    income = export("income")
    assert labelled(income["Summary"], "Net profit")[1:3] == (850, 100)
    assert labelled(income["Summary"], "Licences")[1:3] == (900, 0)
    signed = sum(
        row[5] * (1 if row[0] == "Revenue" else -1)
        for row in income["Transactions"][1:]
    )
    assert signed == 850

    cash = export("cashflow")
    assert labelled(cash["Summary"], "Net cashflow")[1] == 152
    assert labelled(cash["Transactions"], "Totals")[5:8] == (616, 464, 152)
    assert sum(row[7] for row in cash["Transactions"][1:-1]) == 152

    sales = export("sales")
    assert labelled(sales["Transactions"], "Total")[4:9] == (1350, 216, 1566, 566, 1000)
    assert labelled(sales["Summary"], "Beta")[1:5] == (0, 50, 250, 250)

    purchases = export("purchases")
    assert labelled(purchases["Transactions"], "Total")[5:10] == (
        500,
        64,
        564,
        464,
        100,
    )
    assert ("Purchase orders", "Commitments, not spend") in [
        row[:2] for row in purchases["Summary"]
    ]

    vat = export("vat")
    assert labelled(vat["Summary"], "Input VAT")[1] == 64
    assert sum(row[8] for row in vat["Transactions"][1:] if row[0] == "Purchase") == 64


def test_pdfs_show_the_figures(client, db, books):
    headers = auth_headers(user(db, UserRole.ADMIN))
    expected = {
        "income": ("Income statement", "Gross profit", "950.00", "850.00"),
        "cashflow": ("Cashflow statement", "Closing cash", "566.00", "Hardware"),
        "sales": ("Sales report", "All customers", "1,566.00", "1,250.00"),
        "purchases": ("Purchases report", "564.00", "Commitments, not spend"),
        "vat": ("VAT report", "Estimate · not a return", "216.00", "eTIMS"),
    }
    for name, texts in expected.items():
        response = client.get(f"{REPORTS[name]}/pdf", params=query(), headers=headers)
        assert response.headers["content-type"] == "application/pdf"
        text = pdf_text(response.content)
        for wanted in (*texts, "Prepared from recorded transactions", "Page 1"):
            assert wanted in text, (name, wanted)


def test_a_large_amount_stays_on_one_line_of_a_pdf(client, db):
    large = [named("Work", "1234567890.00", TaxType.VAT_16)]
    make_invoice(db, make_customer(db), sent=True, dated=-1, lines=large)
    make_expense(db, make_vendor(db), dated=-1, lines=large)
    headers = auth_headers(user(db, UserRole.ADMIN))
    for name, amount in {
        "sales": "197,530,862.40",
        "purchases": "1,432,098,752.40",
        "vat": "197,530,862.40",
    }.items():
        printed = client.get(f"{REPORTS[name]}/pdf", params=query(), headers=headers)
        # The row and the total below it, whole.
        assert pdf_text(printed.content).count(amount) >= 2, name


def test_typed_text_is_never_markup_or_a_formula(client, db):
    typed = '=1+1 <b>&<img src="x"/>'
    customer = make_customer(db, typed)
    invoice = make_invoice(
        db, customer, sent=True, dated=-1, lines=[named("=HYPERLINK(1) </b>", "10")]
    )
    pay(db, invoice, "10.00", dated=-1)
    vendor = make_vendor(db, "@SUM(1) <i>")
    pay_vendor(db, make_expense(db, vendor, dated=-1), "5.00", dated=-1)
    headers = auth_headers(user(db, UserRole.ADMIN))
    for url in REPORTS.values():
        book = client.get(f"{url}/export", params=query(), headers=headers)
        for sheet in load_workbook(io.BytesIO(book.content)).worksheets:
            for row in sheet.iter_rows():
                assert all(cell.data_type != "f" for cell in row), url
        printed = client.get(f"{url}/pdf", params=query(), headers=headers)
        assert printed.status_code == 200
        if url == REPORTS["income"]:
            assert "=HYPERLINK(1) </b>" in pdf_text(printed.content)
        if url == REPORTS["sales"]:
            assert "=1+1 <b>&" in pdf_text(printed.content)


def test_a_report_too_long_to_print_says_what_to_do(client, db, books, monkeypatch):
    headers = auth_headers(user(db, UserRole.ADMIN))
    monkeypatch.setattr(settings, "REPORT_PDF_MAX_ROWS", 2)
    for name in ("cashflow", "vat"):
        response = client.get(f"{REPORTS[name]}/pdf", params=query(), headers=headers)
        assert response.status_code == 400
        assert "download it as Excel" in response.text
    monkeypatch.setattr(settings, "REPORT_EXPORT_MAX_ROWS", 1)
    response = client.get(f"{REPORTS['sales']}/export", params=query(), headers=headers)
    assert response.status_code == 400


def test_an_empty_report_prints(client, db):
    headers = auth_headers(user(db, UserRole.ADMIN))
    for url in (*REPORTS.values(), *AGED.values()):
        for kind in ("pdf", "export"):
            response = client.get(f"{url}/{kind}", params=query(), headers=headers)
            assert response.status_code == 200, url


def test_a_report_for_an_unknown_customer_is_not_found(db, books):
    request = ReportRequest("Us", period(), KES)
    service = ReportsService(db)
    with pytest.raises(NotFoundException):
        sales_report(service, request, customer_id=books["maker"].id)
    document = sales_report(service, request, customer_id=books["beta"].id)
    assert ("Customer", "Beta") in document.details
    with pytest.raises(BadRequestException):
        document.limit_rows(0, "narrow it")
