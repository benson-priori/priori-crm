"""Core sales rules of the Business Central handoff (sections 3, 4 and 5.1)."""

from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.exceptions import (
    BadRequestException,
    ConflictException,
    ValidationException,
)
from app.common.pagination import PaginationParams
from app.constants.enums import (
    Currency,
    DiscountType,
    InvoiceStatus,
    QuoteStatus,
    TaxType,
)
from app.modules.auth.models import User
from app.modules.customers.models import Customer
from app.modules.customers.schemas import BillingProfileUpdate, CustomerUpdate
from app.modules.customers.service import CustomerService
from app.modules.invoices.models import Invoice
from app.modules.invoices.schemas import InvoiceFilterParams, InvoiceUpdate
from app.modules.invoices.service import InvoiceService
from app.modules.owner.models import FIRST_ORGANISATION_ID
from app.modules.quotes.models import Quote
from app.modules.quotes.schemas import QuoteFilterParams, QuoteUpdate
from app.modules.quotes.service import QuoteService
from tests.conftest import auth_headers, create_organisation
from tests.sales_helpers import (
    day,
    line,
    make_customer,
    make_invoice,
    make_quote,
    pay,
)

PAGE = PaginationParams(page=1, per_page=50, with_total=True)
VAT = TaxType.VAT_16
ZERO = TaxType.VAT_0
EXEMPT = TaxType.EXEMPT


@pytest.fixture
def customer(db):
    return make_customer(db)


# Totals

#: (discount %, [(qty, price, tax)], subtotal, discount, tax, total), as
#: printed by running the prototype's own totals() function in Node.
PROTOTYPE_TOTALS = [
    ("0", [("1", "100", VAT)], "100.00", "0.00", "16.00", "116.00"),
    (
        "10",
        [("1", "0.33", VAT), ("1", "0.33", VAT), ("1", "0.34", VAT)],
        "1.00",
        "0.10",
        "0.15",
        "1.05",
    ),
    (
        "7.5",
        [("3", "33.33", VAT), ("1", "19.99", ZERO), ("2.5", "10.01", VAT)],
        "145.01",
        "10.88",
        "18.50",
        "152.63",
    ),
    (
        "33.33",
        [("1", "100", VAT), ("1", "100", VAT), ("1", "100", EXEMPT)],
        "300.00",
        "99.99",
        "21.34",
        "221.35",
    ),
    ("50", [("1", "0.01", VAT), ("1", "0.01", VAT)], "0.02", "0.01", "0.00", "0.01"),
    ("100", [("2", "50", VAT)], "100.00", "100.00", "0.00", "0.00"),
    (
        "12.5",
        [("7", "21840", VAT), ("1", "35000", VAT), ("3", "2500.55", ZERO)],
        "195381.65",
        "24422.71",
        "26303.20",
        "197262.14",
    ),
]


@pytest.mark.parametrize("case", PROTOTYPE_TOTALS, ids=lambda case: f"{case[0]}%")
def test_totals_match_the_prototype(db, customer, case):
    percent, rows, subtotal, discount, tax, total = case
    values = {"lines": [line(price, qty, kind) for qty, price, kind in rows]}
    if percent != "0":
        values["discount_type"] = DiscountType.PERCENTAGE
        values["discount_percentage"] = Decimal(percent)
    invoice = make_invoice(db, customer, **values)
    quote = make_quote(db, customer, **values)
    for document in (invoice, quote):
        assert document.subtotal == Decimal(subtotal)
        assert document.discount_value == Decimal(discount)
        assert document.tax_total == Decimal(tax)
        assert document.total_due == Decimal(total)


def _with_old_rounding(db, document):
    """Give a document a total the current calculation would not produce."""
    document.tax_total += Decimal("0.01")
    document.total_due += Decimal("0.01")
    if isinstance(document, Invoice):
        document.balance_due += Decimal("0.01")
    db.flush()
    return document.total_due


def test_issued_totals_only_change_when_figures_are_edited(db, customer):
    invoice = make_invoice(db, customer, sent=True)
    old_total = _with_old_rounding(db, invoice)
    service = InvoiceService(db)

    service.update(invoice.id, InvoiceUpdate(notes="Thanks"), invoice.version)
    service.update(invoice.id, InvoiceUpdate(due_date=day(40)), invoice.version)
    # Sending the same VAT and discount back is not a change either.
    service.update(
        invoice.id,
        InvoiceUpdate(vat_enabled=False, discount_type=None),
        invoice.version,
    )
    assert invoice.total_due == old_total

    service.update(invoice.id, InvoiceUpdate(line_items=[line()]), invoice.version)
    assert invoice.total_due == Decimal("100.00")


def test_drafts_are_repriced_when_they_are_issued(db, customer):
    invoice = make_invoice(db, customer)
    _with_old_rounding(db, invoice)
    InvoiceService(db).mark_as_sent(invoice.id)
    assert (invoice.total_due, invoice.balance_due) == (Decimal("100.00"),) * 2

    for issue in (QuoteService.mark_as_sent, QuoteService.approve_quote):
        quote = make_quote(db, customer)
        _with_old_rounding(db, quote)
        issue(QuoteService(db), quote.id)
        assert quote.total_due == Decimal("100.00")


# Derived statuses


def _invoices_in_every_status(db, customer) -> dict[str, Invoice]:
    def late(due):
        return make_invoice(db, customer, sent=True, dated=-20, due=due)

    cases = {
        "draft past due": make_invoice(db, customer, dated=-20, due=-5),
        "sent, due today": late(0),
        "overdue since yesterday": late(-1),
        "part-paid, due today": late(0),
        "part-paid and late": late(-1),
        "paid late": late(-5),
        "cancelled and late": late(-5),
    }
    pay(db, cases["part-paid, due today"], "1.00")
    pay(db, cases["part-paid and late"], "1.00")
    pay(db, cases["paid late"], "100.00")
    InvoiceService(db).cancel_invoice(cases["cancelled and late"].id)
    return cases


def test_invoice_status_is_derived_the_same_in_python_and_sql(db, customer):
    cases = _invoices_in_every_status(db, customer)
    expected = {
        "draft past due": "draft",
        "sent, due today": "sent",
        "overdue since yesterday": "overdue",
        "part-paid, due today": "partial",
        "part-paid and late": "overdue",
        "paid late": "paid",
        "cancelled and late": "canceled",
    }
    in_sql = dict(db.query(Invoice.id, Invoice.status).tuples())
    for name, invoice in cases.items():
        assert invoice.status == expected[name], name
        assert in_sql[invoice.id] == expected[name], name

    service = InvoiceService(db)
    counts = service.get_status_counts()
    for status in InvoiceStatus:
        listed = service.list_invoices(PAGE, InvoiceFilterParams(status=status))
        shown = {cases[name].id for name, value in expected.items() if value == status}
        assert {item.id for item in listed.items} == shown
        assert getattr(counts, status.value) == len(shown)


def test_status_as_of_a_past_date_ignores_later_payments(db, customer):
    invoice = make_invoice(db, customer, sent=True, dated=-30, due=-10)
    pay(db, invoice, "40.00", dated=-15)
    pay(db, invoice, "60.00", dated=-5)
    service = InvoiceService(db)
    for offset, status, balance in (
        (-16, "sent", "100.00"),
        (-15, "partial", "60.00"),
        (-10, "partial", "60.00"),
        (-9, "overdue", "60.00"),
        (-5, "paid", "0.00"),
    ):
        filters = InvoiceFilterParams(as_of=day(offset))
        (row,) = service.list_invoices(PAGE, filters).items
        assert (row.status, row.balance_due) == (status, Decimal(balance)), offset
        counts = service.get_status_counts(as_of=day(offset))
        assert getattr(counts, status) == counts.all == 1
    (row,) = service.list_invoices(PAGE, InvoiceFilterParams(as_of=day(-7))).items
    assert row.days_overdue == 3


def test_quotes_expire_the_day_after_their_valid_until_date(db, customer):
    service = QuoteService(db)
    last_day = make_quote(db, customer, dated=-10, valid=0)
    late = make_quote(db, customer, dated=-10, valid=0)
    late_draft = make_quote(db, customer, dated=-10, valid=-1)
    approved = make_quote(db, customer, dated=-10, valid=0)
    service.mark_as_sent(last_day.id)
    service.mark_as_sent(late.id)
    service.approve_quote(approved.id)
    for quote in (late, approved):
        quote.due_date = day(-1)
    db.flush()

    expected = {
        last_day.id: "sent",
        late.id: "expired",
        late_draft.id: "expired",
        approved.id: "approved",
    }
    assert dict(db.query(Quote.id, Quote.status).tuples()) == expected
    for quote in (last_day, late, late_draft, approved):
        assert quote.status == expected[quote.id]
    listed = service.list_quotes(PAGE, QuoteFilterParams(status=QuoteStatus.EXPIRED))
    assert {item.id for item in listed.items} == {late.id, late_draft.id}


# Editing and cancelling invoices


def test_a_sent_unpaid_invoice_can_be_edited_in_full(db, customer):
    other = make_customer(db)
    invoice = make_invoice(db, customer, sent=True)
    snapshot = invoice.owner_snapshot_id
    InvoiceService(db).update(
        invoice.id,
        InvoiceUpdate(
            customer_id=other.id,
            due_date=day(45),
            line_items=[line("250.00")],
            discount_type=DiscountType.AMOUNT,
            discount_amount=Decimal("50.00"),
            notes="Corrected",
        ),
        invoice.version,
    )
    assert invoice.status == InvoiceStatus.SENT
    assert invoice.customer.id == other.id
    assert invoice.total_due == invoice.balance_due == Decimal("200.00")
    assert snapshot is not None
    assert invoice.owner_snapshot_id == snapshot
    # What is owed moves to the new customer.
    assert (customer.balance, other.balance) == (Decimal("0.00"), Decimal("200.00"))

    event = db.query(AuditEvent).filter_by(action="edited_after_issue").one()
    assert event.entity_id == invoice.id
    assert event.before["total_due"] == "100.00"
    assert event.after["total_due"] == "200.00"
    assert event.after["customer_id"] == str(other.id)


def test_paid_and_cancelled_invoices_cannot_be_edited(db, customer):
    service = InvoiceService(db)
    paid = make_invoice(db, customer, sent=True)
    pay(db, paid, "1.00")
    cancelled = make_invoice(db, customer, sent=True)
    service.cancel_invoice(cancelled.id)
    for invoice, reason in ((paid, "has payments"), (cancelled, "is cancelled")):
        with pytest.raises(BadRequestException, match=reason):
            service.update(invoice.id, InvoiceUpdate(notes="x"), invoice.version)


def test_only_invoices_without_payments_can_be_cancelled(db, customer):
    service = InvoiceService(db)
    for invoice in (
        make_invoice(db, customer),
        make_invoice(db, customer, sent=True),
        make_invoice(db, customer, sent=True, dated=-20, due=-5),
    ):
        service.cancel_invoice(invoice.id)
        assert invoice.status == InvoiceStatus.CANCELED
        assert invoice.canceled_at is not None
    for amount in ("1.00", "100.00"):
        invoice = make_invoice(db, customer, sent=True)
        pay(db, invoice, amount)
        with pytest.raises(BadRequestException, match="payments"):
            service.cancel_invoice(invoice.id)


def test_a_duplicate_invoice_starts_afresh_on_the_customers_terms(db):
    customer = make_customer(db, payment_terms_days=7)
    original = make_invoice(
        db, customer, sent=True, dated=-40, due=-30, rfq_number="PO-9"
    )
    pay(db, original, "100.00")
    copy_id = InvoiceService(db).duplicate_invoice(original.id).new_invoice_id
    copy = db.get(Invoice, copy_id)
    assert copy.status == InvoiceStatus.DRAFT
    assert (copy.transaction_date, copy.due_date) == (day(0), day(7))
    assert copy.rfq_number is None
    assert copy.amount_paid == 0
    assert copy.invoice_reference != original.invoice_reference


# Quotes


def test_a_sent_quote_can_be_edited_until_it_expires(db, customer):
    service = QuoteService(db)
    quote = make_quote(db, customer)
    service.mark_as_sent(quote.id)
    service.update(quote.id, QuoteUpdate(line_items=[line("300")]), quote.version)
    assert quote.total_due == Decimal("300.00")
    assert quote.status == QuoteStatus.SENT

    quote.transaction_date = day(-5)
    quote.due_date = day(-1)
    db.flush()
    for action in (
        lambda: service.update(quote.id, QuoteUpdate(notes="x"), quote.version),
        lambda: service.approve_quote(quote.id),
        lambda: service.mark_as_sent(quote.id),
        lambda: service.convert_to_invoice(quote.id),
    ):
        with pytest.raises(BadRequestException, match="Duplicate it"):
            action()


def test_an_approved_quote_cannot_be_edited(db, customer):
    quote = make_quote(db, customer)
    QuoteService(db).approve_quote(quote.id)
    with pytest.raises(BadRequestException, match="Cannot edit"):
        QuoteService(db).update(quote.id, QuoteUpdate(notes="x"), quote.version)


def test_a_quote_edit_keeps_the_discount_it_does_not_mention(db, customer):
    quote = make_quote(
        db,
        customer,
        discount_type=DiscountType.PERCENTAGE,
        discount_percentage=Decimal("10"),
    )
    QuoteService(db).update(quote.id, QuoteUpdate(notes="x"), quote.version)
    assert quote.discount_percentage == Decimal("10")
    assert quote.total_due == Decimal("90.00")


@pytest.mark.parametrize("approve", [False, True])
def test_converting_a_quote(db, approve):
    customer = make_customer(db, payment_terms_days=14)
    service = QuoteService(db)
    quote = make_quote(
        db,
        customer,
        lines=[line("100", tax_type=VAT)],
        discount_type=DiscountType.PERCENTAGE,
        discount_percentage=Decimal("10"),
        rfq_rfp_number="RFQ-1",
    )
    with pytest.raises(BadRequestException, match="sent or approved"):
        service.convert_to_invoice(quote.id)
    service.mark_as_sent(quote.id)
    if approve:
        service.approve_quote(quote.id)

    invoice = db.get(Invoice, service.convert_to_invoice(quote.id)["invoice_id"])
    assert invoice.status == InvoiceStatus.DRAFT
    assert (invoice.transaction_date, invoice.due_date) == (day(0), day(14))
    assert invoice.total_due == quote.total_due == Decimal("104.40")
    assert invoice.rfq_number == "RFQ-1"
    assert quote.status == QuoteStatus.INVOICED
    assert quote.approved_at is not None
    db.refresh(invoice)
    assert invoice.quote_id == quote.id
    with pytest.raises(BadRequestException, match="already been converted"):
        service.convert_to_invoice(quote.id)


def test_deleting_the_draft_invoice_opens_the_quote_again(db, customer):
    service = QuoteService(db)
    quote = make_quote(db, customer)
    service.approve_quote(quote.id)
    first = service.convert_to_invoice(quote.id)["invoice_id"]
    db.commit()
    InvoiceService(db).delete_invoice(first)

    db.refresh(quote)
    assert quote.status == QuoteStatus.APPROVED
    assert quote.related_invoice_id is None
    assert service.convert_to_invoice(quote.id)["invoice_id"] != first


def test_duplicating_an_expired_quote(db, customer):
    quote = make_quote(db, customer, dated=-60, valid=-1, notes="Keep")
    copy = QuoteService(db).duplicate_quote(quote.id)
    assert copy.id != quote.id
    assert copy.status == QuoteStatus.DRAFT
    assert (copy.transaction_date, copy.due_date) == (day(0), day(30))
    assert (copy.notes, copy.total_due) == ("Keep", quote.total_due)
    assert quote.status == QuoteStatus.EXPIRED


# Currency


def test_documents_use_the_customers_currency(db):
    customer = make_customer(db, currency="USD")
    assert make_quote(db, customer).currency == Currency.USD
    assert make_invoice(db, customer).currency == Currency.USD
    for make in (make_quote, make_invoice):
        with pytest.raises(BadRequestException, match="single currency"):
            make(db, customer, currency="KES")
    quote = make_quote(db, customer)
    with pytest.raises(BadRequestException, match="single currency"):
        QuoteService(db).update(quote.id, QuoteUpdate(currency="KES"), quote.version)


def test_only_a_deal_quote_may_use_the_other_billing_profile(db, customer):
    service = QuoteService(db)
    assert service._document_currency(customer, "USD", deal_id=uuid4()) == "USD"
    with pytest.raises(BadRequestException, match="single currency"):
        service._document_currency(customer, "USD")
    without_profiles = SimpleNamespace(currency="KES", billing_profiles=[])
    with pytest.raises(BadRequestException, match="single currency"):
        service._document_currency(without_profiles, "USD", deal_id=uuid4())


def test_a_new_customer_brings_their_currency(db, customer):
    american = make_customer(db, currency="USD")
    invoice = make_invoice(db, customer)
    InvoiceService(db).update(
        invoice.id, InvoiceUpdate(customer_id=american.id), invoice.version
    )
    assert invoice.currency == Currency.USD


def test_an_older_quote_in_another_currency_can_still_be_edited(db, customer):
    quote = make_quote(db, customer)
    quote.currency = "USD"
    db.flush()
    QuoteService(db).update(
        quote.id, QuoteUpdate(currency="USD", notes="x"), quote.version
    )
    assert (quote.currency, quote.notes) == ("USD", "x")


def test_the_customers_currency_is_fixed_once_they_have_documents(db, customer):
    service = CustomerService(db)
    service.update(customer.id, CustomerUpdate(currency="USD"), customer.version)
    make_quote(db, customer)
    with pytest.raises(BadRequestException, match="Cannot change currency"):
        service.update(customer.id, CustomerUpdate(currency="KES"), customer.version)


# Customers


def test_names_are_unique_whatever_their_case(db):
    acme = make_customer(db, "Acme Ltd")
    other = make_customer(db, "Other Ltd")
    service = CustomerService(db)
    with pytest.raises(ConflictException, match="already exists"):
        make_customer(db, " ACME ltd ")
    with pytest.raises(ConflictException, match="already exists"):
        service.update(other.id, CustomerUpdate(company_name="acme LTD"), other.version)
    db.refresh(other)
    # Changing only the case of one's own name is fine, and so is reusing the
    # name of a deleted customer.
    service.update(acme.id, CustomerUpdate(company_name="ACME Ltd"), acme.version)
    service.delete(acme.id)
    assert make_customer(db, "Acme Ltd").id != acme.id


def test_kra_pins_are_checked_for_kenyan_customers(db):
    assert make_customer(db, vat_number="p051234567q").vat_number == "P051234567Q"
    with pytest.raises(ValidationException):
        make_customer(db, vat_number="12345")
    assert make_customer(db, country="UG", vat_number="12345").vat_number == "12345"

    # One saved before the check does not block other edits.
    old = make_customer(db)
    old.vat_number = "OLD-1"
    db.flush()
    service = CustomerService(db)
    service.update(old.id, CustomerUpdate(city="Nakuru"), old.version)
    with pytest.raises(ValidationException):
        service.update(old.id, CustomerUpdate(vat_number="OLD-2"), old.version)


def test_terms_and_credit_limit_live_on_the_own_currency_profile(db):
    customer = make_customer(
        db, currency="USD", payment_terms_days=45, credit_limit=Decimal("5000")
    )
    assert customer.payment_terms_days == 45
    assert customer.credit_limit == Decimal("5000")
    terms = {p.currency: p.payment_terms for p in customer.billing_profiles}
    assert terms["USD"] == "45 days"
    assert terms["KES"] != "45 days"

    service = CustomerService(db)
    service.update(
        customer.id,
        CustomerUpdate(payment_terms_days=0, credit_limit=Decimal("0")),
        customer.version,
    )
    assert customer.payment_terms_days == 0
    assert customer.credit_limit == 0
    profile = next(p for p in customer.billing_profiles if p.currency == "USD")
    service.update_profile(
        customer.id,
        "USD",
        BillingProfileUpdate(payment_terms="7 days"),
        profile.version,
    )
    assert customer.payment_terms_days == 7


def test_owing_and_overdue_filters_match_their_counts(db):
    clear, owing, overdue, paid = (
        make_customer(db, name) for name in ("Clear", "Owing", "Overdue", "Paid")
    )
    make_invoice(db, clear)  # a draft is not owed yet
    make_invoice(db, owing, sent=True)
    make_invoice(db, overdue, sent=True, dated=-20, due=-1)
    pay(db, make_invoice(db, paid, sent=True, dated=-20, due=-1), "100.00")

    service = CustomerService(db)
    found = {
        status: {c.id for c in service.list_customers(PAGE, status=status).items}
        for status in ("owing", "overdue")
    }
    assert found == {"owing": {owing.id, overdue.id}, "overdue": {overdue.id}}
    counts = service.get_status_counts()
    assert (counts.all, counts.owing, counts.overdue) == (4, 2, 1)


def test_customers_are_found_by_code_and_phone(db):
    wanted = make_customer(db, phone="+254711222333")
    make_customer(db, phone="+254799888777")
    assert wanted.customer_code == "CUS-0001"
    service = CustomerService(db)
    for search in ("cus-0001", "711222"):
        rows = service.list_customers(PAGE, search=search).items
        assert [row.id for row in rows] == [wanted.id]


def test_the_balance_is_the_sum_of_issued_unpaid_invoices(db, customer):
    make_invoice(db, customer)
    sent = make_invoice(db, customer, sent=True)
    make_invoice(db, customer, sent=True, lines=[line("50")])
    pay(db, sent, "30.00")
    db.refresh(customer)
    assert customer.balance == Decimal("120.00")


# The overdue email


def test_each_overdue_invoice_is_announced_once(db, customer):
    service = InvoiceService(db)
    late = make_invoice(db, customer, sent=True, dated=-20, due=-1)
    make_invoice(db, customer, sent=True, dated=-20, due=0)
    make_invoice(db, customer, dated=-20, due=-1)
    assert service.notify_overdue() == 1
    assert service.notify_overdue() == 0

    # A new due date that also passes is announced again.
    db.expire_all()
    service.update(late.id, InvoiceUpdate(due_date=day(-2)), late.version)
    assert service.notify_overdue() == 1


# Several organisations


def test_numbers_and_names_are_per_organisation(db):
    beta = create_organisation(db, "Beta", "beta")
    for organisation_id in (FIRST_ORGANISATION_ID, beta.id):
        with tenancy.organisation_scope(organisation_id, db):
            customer = make_customer(db, "Same Name")
            invoice = make_invoice(db, customer, sent=True)
            payment = pay(db, invoice, "10.00")
            assert customer.customer_code == "CUS-0001"
            assert invoice.invoice_reference == "INV-0001"
            assert payment.payment_number == "PMT-0001"
            db.commit()


def test_lists_and_jobs_stay_inside_the_organisation(db, customer):
    make_invoice(db, customer, sent=True, dated=-20, due=-1)
    db.commit()
    beta = create_organisation(db, "Beta", "beta")
    with tenancy.organisation_scope(beta.id, db):
        assert InvoiceService(db).get_status_counts().all == 0
        assert InvoiceService(db).notify_overdue() == 0
        counts = CustomerService(db).get_status_counts()
        assert (counts.all, counts.owing, counts.overdue) == (0, 0, 0)
        assert db.query(Customer).count() == 0
        db.commit()
    assert InvoiceService(db).notify_overdue() == 1


# The HTTP contract


@pytest.fixture
def api(client, db):
    user = User(
        email="sales@core.test",
        password_hash="x",
        first_name="Ada",
        last_name="Obi",
        role="admin",
    )
    db.add(user)
    db.commit()
    headers = auth_headers(user)

    def call(method: str, path: str, status: int = 200, **kwargs):
        response = client.request(method, f"/api/v1{path}", headers=headers, **kwargs)
        assert response.status_code == status, response.text
        return response.json()

    return call


def test_the_api_exposes_the_new_fields(api, db):
    created = api(
        "POST",
        "/customers",
        201,
        json={
            "customerType": "business",
            "companyName": "Api Ltd",
            "country": "KE",
            "paymentTermsDays": 7,
            "creditLimit": "1000.00",
        },
    )
    assert created["customer_code"] == "CUS-0001"
    assert created["payment_terms_days"] == 7

    customer = db.get(Customer, UUID(created["id"]))
    quote = make_quote(db, customer, dated=-1)
    QuoteService(db).mark_as_sent(quote.id)
    invoice_id = QuoteService(db).convert_to_invoice(quote.id)["invoice_id"]
    InvoiceService(db).mark_as_sent(invoice_id)
    pay(db, db.get(Invoice, invoice_id), "40.00")
    db.commit()

    invoice = api("GET", f"/invoices/{invoice_id}")
    assert invoice["status"] == "partial"
    assert invoice["quote_id"] == str(quote.id)
    assert invoice["is_editable"] is False

    payments = api("GET", f"/customers/{customer.id}/payments")
    assert [p["payment_number"] for p in payments["items"]] == ["PMT-0001"]
    assert payments["items"][0]["invoice_id"] == str(invoice_id)

    copy = api("POST", f"/quotes/{quote.id}/duplicate", 201)
    assert copy["status"] == "draft"

    # The payment was made today, so yesterday the invoice was still unpaid.
    counts = api("GET", f"/invoices/counts?asOf={day(-1).isoformat()}")
    assert (counts["sent"], counts["partial"]) == (1, 0)
