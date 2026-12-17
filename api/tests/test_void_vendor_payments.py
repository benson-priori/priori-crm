"""Taking back a vendor payment that was recorded by mistake."""

import io
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.pagination import PaginationParams
from app.common.voiding import PaymentState
from app.constants.enums import ExpenseStatus, UserRole
from app.modules.auth.models import User
from app.modules.expenses.schemas import VendorPaymentFilterParams
from tests.conftest import USING_POSTGRES, auth_headers, create_organisation
from tests.purchase_helpers import expenses, make_expense, make_vendor, pay_vendor
from tests.sales_helpers import day, line
from tests.scratch_database import Scratch, copy_of, template_at

PAGE = PaginationParams(page=1, per_page=50, with_total=True)
WRONG = "Entered twice"


def headers(db, role: UserRole) -> dict[str, str]:
    user = User(
        email=f"{role.value}@void.test",
        password_hash="x",
        first_name="Ada",
        last_name="Obi",
        role=role.value,
    )
    db.add(user)
    db.commit()
    return auth_headers(user)


@pytest.fixture
def vendor(db):
    return make_vendor(db, "Amani Supplies", email="amani@vendor.example.com")


@pytest.fixture
def expense(db, vendor):
    return make_expense(db, vendor, dated=-9, due=-3, lines=[line("100.00")])


def test_voiding_owes_the_amount_again(db, expense):
    kept = pay_vendor(db, expense, "30.00")
    wrong = pay_vendor(db, expense, "70.00", reference="TRX-2")
    assert expense.status == ExpenseStatus.PAID
    version = expense.version

    expenses(db).void_payment(expense.id, wrong.id, WRONG)

    assert expense.status == ExpenseStatus.OVERDUE
    assert (expense.amount_paid, expense.balance_due) == (D("30.00"), D("70.00"))
    assert expense.paid_at is None
    assert expense.version == version + 1
    db.refresh(expense)
    assert [payment.id for payment in expense.payments] == [kept.id]
    [voided] = expense.voided_payments
    assert (voided.id, voided.void_reason) == (wrong.id, WRONG)
    assert voided.voided_at is not None

    event = db.query(AuditEvent).filter_by(action="payment_voided").one()
    assert (event.entity_type, event.entity_id) == ("expense", expense.id)
    assert event.after["reason"] == WRONG


def test_credit_goes_when_the_overpayment_is_voided(db, vendor, expense):
    pay_vendor(db, expense, "100.00")
    extra = pay_vendor(db, expense, "50.00", reference="TRX-2")
    expenses(db).void_payment(expense.id, extra.id, WRONG)
    assert expense.balance_due == D("0.00")
    assert expense.status == ExpenseStatus.PAID
    assert expense.paid_at is not None


def test_without_other_payments_it_can_be_cancelled_or_paid_again(db, expense):
    service = expenses(db)
    wrong = pay_vendor(db, expense, "10.00")
    with pytest.raises(BadRequestException, match="with payments"):
        service.cancel(expense.id)
    service.void_payment(expense.id, wrong.id, WRONG)

    # The same details again are no repeat of a payment that does not count.
    again = pay_vendor(db, expense, "10.00")
    service.void_payment(expense.id, again.id, WRONG)
    assert service.cancel(expense.id).status == ExpenseStatus.CANCELED

    # The history keeps both, although their expense is cancelled.
    voided = VendorPaymentFilterParams(state=PaymentState.VOIDED)
    assert len(service.list_payments(PAGE, voided).items) == 2


def test_a_payment_is_voided_once_and_on_its_own_expense(db, vendor, expense):
    service = expenses(db)
    other = make_expense(db, vendor)
    wrong = pay_vendor(db, expense, "10.00")
    with pytest.raises(NotFoundException):
        service.void_payment(other.id, wrong.id, WRONG)
    service.void_payment(expense.id, wrong.id, WRONG)
    with pytest.raises(BadRequestException, match="already voided"):
        service.void_payment(expense.id, wrong.id, WRONG)
    assert expense.amount_paid == D("0.00")


def test_the_list_shows_recorded_voided_or_all(db, expense):
    service = expenses(db)
    kept = pay_vendor(db, expense, "40.00")
    wrong = pay_vendor(db, expense, "5.00", reference="TRX-2")
    service.void_payment(expense.id, wrong.id, WRONG)

    def found(**values):
        given = VendorPaymentFilterParams(**values)
        totals = [(t.amount, t.count) for t in service.payment_totals(given)]
        return {row.id for row in service.list_payments(PAGE, given).items}, totals

    assert found() == ({kept.id}, [(D("40.00"), 1)])
    assert found(state=PaymentState.VOIDED) == ({wrong.id}, [(D("5.00"), 1)])
    assert found(state=PaymentState.ALL)[0] == {kept.id, wrong.id}


def _cells(content: bytes) -> list:
    return [
        row
        for sheet in load_workbook(io.BytesIO(content))
        for row in sheet.iter_rows(values_only=True)
    ]


#: Set on every change, so never the same again.
STAMPS = {"version", "updated_at", "generated_at"}


def _steady(value):
    if isinstance(value, dict):
        return {k: _steady(v) for k, v in value.items() if k not in STAMPS}
    return [_steady(v) for v in value] if isinstance(value, list) else value


@pytest.mark.parametrize("cash_date", [-8, -1])
def test_every_figure_is_as_if_it_was_never_paid(
    db, client, vendor, expense, cash_date
):
    """On screen and in Excel, today and on a past date."""
    pay_vendor(db, expense, "30.00", dated=-5)
    manager = headers(db, UserRole.MANAGER)
    to = {"currency": "KES"}
    dates = {**to, "range": "custom", "dateFrom": day(-6), "dateTo": day(0)}
    account = {**to, "period_start": day(-6), "period_end": day(0)}
    card = {"period_start": day(-9), "period_end": day(0)}
    past = {"asOf": day(-1)}
    at = f"vendors/{vendor.id}"
    reads = [
        ("expenses", {"withTotal": True}),
        ("expenses", past),
        ("expenses/counts", past),
        ("expenses/totals", {}),
        ("expenses/totals", past),
        ("expenses/spending", {}),
        ("expenses/stats/summary", {}),
        ("expenses/payments", {"withTotal": True}),
        ("expenses/payments/totals", {}),
        ("expenses/export/excel", {}),
        ("expenses/export/excel", past),
        ("vendors", {}),
        ("vendors/counts", {}),
        (at, {}),
        (f"{at}/payables", {}),
        (f"{at}/transactions", {}),
        (f"{at}/cards/bills", card),
        (f"{at}/cards/payments", card),
        (f"{at}/statement", account),
        (f"{at}/statement", {**to, "range": "all"}),
        (f"{at}/statement/excel", account),
        (f"{at}/statement/email-draft", account),
        ("dashboard", dates),
        ("reports/purchases", dates),
        ("reports/purchases/ledger", dates),
        ("reports/purchases/export", dates),
        ("reports/aged-payables", to),
        ("reports/aged-payables/detail", to),
        ("statements/cashflow", dates),
        ("statements/cashflow/transactions", dates),
        ("statements/cashflow/counts", dates),
        ("statements/cashflow/export", dates),
        ("statements/overview", dates),
    ]

    def snapshot():
        answers = []
        for path, params in reads:
            answer = client.get(f"/api/v1/{path}", headers=manager, params=params)
            assert answer.status_code == 200, (path, answer.text)
            is_json = "json" in answer.headers["content-type"]
            body = _steady(answer.json()) if is_json else _cells(answer.content)
            answers.append((path, body))
        return answers

    before = snapshot()
    wrong = pay_vendor(db, expense, "60.00", dated=cash_date, reference="TRX-2")
    db.commit()
    changed = [a[0] for a, b in zip(before, snapshot(), strict=True) if a != b]
    # The check means something only where the payment did count.
    assert {"expenses", f"{at}/statement", "statements/cashflow", "dashboard"} <= set(
        changed
    )

    expenses(db).void_payment(expense.id, wrong.id, WRONG)
    db.commit()
    for was, now in zip(before, snapshot(), strict=True):
        assert now == was


def test_who_may_void(db, client, expense):
    wrong = pay_vendor(db, expense, "10.00")
    db.commit()
    void = f"/api/v1/expenses/{expense.id}/payments/{wrong.id}/void"
    member, manager = (headers(db, r) for r in (UserRole.MEMBER, UserRole.MANAGER))
    reason = {"reason": WRONG}
    assert client.post(void, headers=member, json=reason).status_code == 403
    blank = client.post(void, headers=manager, json={"reason": "  "})
    assert blank.status_code == 422
    body = client.post(void, headers=manager, json=reason).json()
    assert (body["payments"], body["amount_paid"]) == ([], "0.00")
    assert body["voided_payments"][0]["void_reason"] == WRONG
    assert body["voided_payments"][0]["voided_by"] is not None
    assert client.post(void, headers=manager, json=reason).status_code == 400

    listed = "/api/v1/expenses/payments"
    assert client.get(listed, headers=member).json()["items"] == []
    [row] = client.get(listed, headers=member, params={"state": "voided"}).json()[
        "items"
    ]
    assert row["void_reason"] == WRONG


def test_another_organisation_cannot_void_it(db, expense):
    paid = pay_vendor(db, expense, "10.00")
    other = create_organisation(db, "Other Ltd", "other-void")
    db.commit()
    with tenancy.organisation_scope(other.id, db), pytest.raises(NotFoundException):
        expenses(db).void_payment(expense.id, paid.id, WRONG)


# The migration

BEFORE, AFTER = "f2b3c4d5e6a7", "a3c4d5e6f7b8"


@pytest.mark.no_db
@pytest.mark.skipif(not USING_POSTGRES, reason="migrations need PostgreSQL")
def test_the_migration_goes_down_only_without_voided_payments():
    with template_at(BEFORE) as template, copy_of(template, Scratch) as database:
        vendor = database.add("vendors", vendor_name="Acme", currency="KES")
        expense = database.add(
            "expenses",
            vendor_id=vendor,
            expense_number="EXP-20260901-001",
            expense_reference="EXP-0001",
            expense_date="2026-09-01",
            due_date="2026-09-30",
            category="Other",
            currency="KES",
            subtotal=100,
            total_due=100,
            amount_paid=40,
            balance_due=60,
        )
        database.add(
            "expense_payments",
            expense_id=expense,
            payment_number="VP-0001",
            amount=40,
            payment_date="2026-09-02",
        )
        before = database.run("SELECT * FROM expense_payments")

        database.move("upgrade", AFTER)
        [row] = database.run("SELECT * FROM expense_payments")
        assert (row["voided_at"], row["void_reason"]) == (None, None)
        database.move("downgrade", BEFORE)
        assert database.run("SELECT * FROM expense_payments") == before

        database.move("upgrade", AFTER)
        database.run(
            "UPDATE expense_payments SET voided_at = now(), void_reason = 'Wrong'"
        )
        refused = database.alembic("downgrade", BEFORE)
        assert refused.returncode != 0
        assert "1 voided vendor payment(s) would count again" in refused.stderr
