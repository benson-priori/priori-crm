"""The payments list, and taking back a payment recorded by mistake."""

from decimal import Decimal as D

import pytest

from app.common.audit import AuditEvent
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.pagination import PaginationParams
from app.common.report_periods import Comparison
from app.constants.enums import InvoiceStatus, PaymentMethod, QuoteStatus, UserRole
from app.modules.auth.models import User
from app.modules.customers.service import CustomerService
from app.modules.invoices.schemas import (
    InvoiceUpdate,
    PaymentFilterParams,
    PaymentState,
)
from app.modules.invoices.service import InvoiceService
from app.modules.quotes.service import QuoteService
from app.modules.reports.service import ReportsService
from app.modules.statements.schemas import RangePreset, ReportPeriod
from tests.conftest import auth_headers, create_organisation
from tests.sales_helpers import day, make_customer, make_invoice, make_quote, pay

PAGE = PaginationParams(page=1, per_page=50, with_total=True)
WRONG = "Entered twice"


@pytest.fixture
def customer(db):
    return make_customer(db)


def headers(db, role: UserRole) -> dict[str, str]:
    user = User(
        email=f"{role.value}@payments.test",
        password_hash="x",
        first_name="Ada",
        last_name="Obi",
        role=role.value,
    )
    db.add(user)
    db.commit()
    return auth_headers(user)


# Voiding


def test_voiding_makes_the_invoice_owe_the_amount_again(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    kept = pay(db, invoice, "30.00")
    wrong = pay(db, invoice, "70.00")
    assert invoice.status == InvoiceStatus.PAID
    version = invoice.version

    InvoiceService(db).void_payment(invoice.id, wrong.id, WRONG)

    assert invoice.status == InvoiceStatus.PARTIAL
    assert (invoice.amount_paid, invoice.balance_due) == (D("30.00"), D("70.00"))
    assert invoice.paid_at is None
    assert invoice.version == version + 1
    assert customer.balance == D("70.00")
    db.refresh(invoice)
    assert [payment.id for payment in invoice.payments] == [kept.id]
    [voided] = invoice.voided_payments
    assert (voided.id, voided.void_reason) == (wrong.id, WRONG)
    assert voided.voided_at is not None

    event = db.query(AuditEvent).filter_by(action="payment_voided").one()
    assert event.entity_id == invoice.id
    assert event.after["reason"] == WRONG


def test_an_invoice_without_other_payments_can_be_changed_again(db, customer):
    service = InvoiceService(db)
    invoice = make_invoice(db, customer, sent=True)
    wrong = pay(db, invoice, "100.00")
    with pytest.raises(BadRequestException, match="has payments"):
        service.update(invoice.id, InvoiceUpdate(notes="x"), invoice.version)

    service.void_payment(invoice.id, wrong.id, WRONG)

    service.update(invoice.id, InvoiceUpdate(notes="x"), invoice.version)
    assert service.cancel_invoice(invoice.id).status == InvoiceStatus.CANCELED


def test_credit_goes_when_the_overpayment_is_voided(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    pay(db, invoice, "100.00")
    extra = pay(db, invoice, "50.00")
    InvoiceService(db).void_payment(invoice.id, extra.id, WRONG)
    assert invoice.balance_due == D("0.00")
    assert invoice.status == InvoiceStatus.PAID
    assert invoice.paid_at is not None


def test_a_payment_is_voided_once_and_on_its_own_invoice(db, customer):
    service = InvoiceService(db)
    invoice = make_invoice(db, customer, sent=True)
    other = make_invoice(db, customer, sent=True)
    wrong = pay(db, invoice, "10.00")
    with pytest.raises(NotFoundException):
        service.void_payment(other.id, wrong.id, WRONG)
    service.void_payment(invoice.id, wrong.id, WRONG)
    with pytest.raises(BadRequestException, match="already voided"):
        service.void_payment(invoice.id, wrong.id, WRONG)
    assert invoice.amount_paid == D("0.00")


def test_a_voided_payment_counts_in_no_period(db, customer):
    """Neither today nor on a past date, on the statement or in the reports."""
    invoice = make_invoice(db, customer, sent=True, dated=-9)
    wrong = pay(db, invoice, "60.00", dated=-5)
    InvoiceService(db).void_payment(invoice.id, wrong.id, WRONG)
    db.commit()

    [row] = (
        InvoiceService(db).list_invoices(PAGE, _invoice_filters(as_of=day(-2))).items
    )
    assert row.balance_due == D("100.00")

    customers = CustomerService(db)
    for start in (-9, -3):
        statement = customers.generate_statement(customer.id, day(start), day(0))
        [section] = statement.sections
        assert section.outstanding_total == D("100.00")
        assert section.reconciled
    assert customers.get_payments(customer.id, PAGE).items == []

    period = ReportPeriod.resolve(
        RangePreset.CUSTOM, day(-9), day(0), Comparison.PREVIOUS
    )
    metrics = ReportsService(db).get_sales_summary(period, "KES").metrics
    assert metrics.outstanding_balance == D("100.00")
    assert metrics.collected == D("0.00")


def _invoice_filters(**values):
    from app.modules.invoices.schemas import InvoiceFilterParams

    return InvoiceFilterParams(**values)


# The list


def test_the_list_is_narrowed_and_totalled_by_currency(db):
    service = InvoiceService(db)
    amani = make_customer(db, "Amani Stores")
    baraka = make_customer(db, "Baraka Traders", currency="USD")
    shillings = make_invoice(db, amani, sent=True, dated=-9)
    dollars = make_invoice(db, baraka, sent=True, dated=-9, currency="USD")
    old = pay(db, shillings, "40.00", dated=-8, reference="QWE123")
    cash = pay(
        db, shillings, "70.00", payment_method=PaymentMethod.CASH, reference=None
    )
    foreign = pay(db, dollars, "25.00", dated=-1)
    wrong = pay(db, dollars, "5.00", dated=-1)
    service.void_payment(dollars.id, wrong.id, WRONG)

    def found(**values):
        rows = service.list_payments(PAGE, PaymentFilterParams(**values))
        assert rows.metadata.total == len(rows.items)
        return [row.id for row in rows.items]

    assert found() == [cash.id, foreign.id, old.id]
    assert found(state=PaymentState.VOIDED) == [wrong.id]
    assert len(found(state=PaymentState.ALL)) == 4
    assert found(currency="USD") == [foreign.id]
    assert found(customer_id=amani.id) == [cash.id, old.id]
    assert found(method=PaymentMethod.CASH) == [cash.id]
    assert found(date_from=day(-8), date_to=day(-1)) == [foreign.id, old.id]
    assert found(search="qwe") == [old.id]
    assert found(search="baraka") == [foreign.id]
    assert found(search=shillings.invoice_reference) == [cash.id, old.id]

    totals = service.payment_totals(PaymentFilterParams())
    assert [(row.currency, row.amount, row.count) for row in totals] == [
        ("KES", D("110.00"), 2),
        ("USD", D("25.00"), 1),
    ]


def test_who_may_do_what(client, db, customer):
    invoice = make_invoice(db, customer, sent=True)
    wrong = pay(db, invoice, "10.00")
    db.commit()
    void = f"/api/v1/invoices/{invoice.id}/payments/{wrong.id}/void"
    payments = "/api/v1/invoices/payments"
    member, manager = (headers(db, r) for r in (UserRole.MEMBER, UserRole.MANAGER))

    [row] = client.get(payments, headers=member).json()["items"]
    assert row["customer_name"] == customer.display_name
    assert row["invoice_id"] == str(invoice.id)
    assert client.get(f"{payments}/totals", headers=member).status_code == 403
    reason = {"reason": WRONG}
    assert client.post(void, headers=member, json=reason).status_code == 403

    blank = client.post(void, headers=manager, json={"reason": "  "})
    assert blank.status_code == 422
    body = client.post(void, headers=manager, json=reason).json()
    assert (body["payments"], body["amount_paid"]) == ([], "0.00")
    assert body["voided_payments"][0]["void_reason"] == WRONG
    assert body["voided_payments"][0]["voided_by"] is not None
    assert client.get(f"{payments}/totals", headers=manager).json() == []


def test_another_organisation_sees_no_payments(db, customer):
    from app.common import tenancy

    invoice = make_invoice(db, customer, sent=True)
    paid = pay(db, invoice, "10.00")
    other = create_organisation(db, "Other Ltd", "other-payments")
    db.commit()
    with tenancy.organisation_scope(other.id, db):
        service = InvoiceService(db)
        assert service.list_payments(PAGE, PaymentFilterParams()).items == []
        assert service.payment_totals(PaymentFilterParams()) == []
        with pytest.raises(NotFoundException):
            service.void_payment(invoice.id, paid.id, WRONG)


# Quotes


def test_a_draft_quote_can_be_deleted_after_it_expired(db, customer):
    service = QuoteService(db)
    draft = make_quote(db, customer, dated=-9, valid=-1)
    sent = make_quote(db, customer, dated=-9, valid=-1)
    sent.stored_status = "sent"
    db.flush()
    shown = {quote.id: quote for quote in service.list_quotes(PAGE).items}
    assert {quote.status for quote in shown.values()} == {QuoteStatus.EXPIRED}
    assert (shown[draft.id].is_draft, shown[sent.id].is_draft) == (True, False)
    service.delete_quote(draft.id)
    with pytest.raises(NotFoundException):
        service.get_by_id(draft.id)
    with pytest.raises(BadRequestException):
        service.delete_quote(sent.id)
