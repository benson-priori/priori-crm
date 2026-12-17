"""Emailing documents: one path for every kind, from the click to delivery."""

import io
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email import message_from_string
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID

import pytest
from pypdf import PdfReader
from sqlalchemy.orm import sessionmaker

import app.lib.email as email_module
from app.common import tenancy
from app.common.audit import AuditEvent
from app.common.document_email import (
    REPEAT_WINDOW,
    DocumentSendRequest,
    StatementTotals,
    statement_body,
)
from app.common.email_outbox import (
    CLAIM_TIME,
    MAX_DELIVERY_ATTEMPTS,
    EmailOutbox,
    EmailOutboxService,
)
from app.common.exceptions import EmailDeliveryException
from app.constants.enums import SalesQuoteStatus
from app.lib.config import settings
from app.lib.email import EmailService
from app.modules.auth.models import User
from app.modules.customers.service import CustomerService
from app.modules.invoices.models import Invoice
from app.modules.invoices.service import InvoiceService
from app.modules.owner.models import OwnerProfile
from app.modules.products.models import Product
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.sales_quotes.models import SalesQuote
from tests.conftest import (
    FIRST_ORGANISATION_ID,
    USING_POSTGRES,
    auth_headers,
    create_organisation,
    engine,
)
from tests.desk import (
    join,
    make_company,
    make_deal,
    make_person,
    make_sales_quote,
    save_settings,
)
from tests.purchase_helpers import make_expense, make_order, make_vendor
from tests.sales_helpers import make_customer, make_invoice, make_quote, pay

pytestmark = pytest.mark.skipif(not USING_POSTGRES, reason="needs PostgreSQL")

API = "/api/v1"
#: Every document that can be emailed, and what managing purchases gates.
KINDS = (
    "invoice",
    "quote",
    "purchase_order",
    "sales_quote",
    "customer_statement",
    "vendor_statement",
)
MANAGERS_ONLY = ("purchase_order", "vendor_statement")


@pytest.fixture
def outgoing(monkeypatch):
    """Every email handed to the provider. ``refuse`` makes it say no."""
    sent = SimpleNamespace(messages=[], refuse=False, during=None)

    def send_once(_self, recipient, subject, html, text, attachments=None, reply=None):
        if sent.during:
            sent.during()
        if sent.refuse:
            raise EmailDeliveryException("Rejected: them@acme.example.com", recipient)
        sent.messages.append(
            SimpleNamespace(
                recipient=recipient,
                subject=subject,
                html=html,
                text=text,
                files={name: content for name, content, _ in attachments or []},
                reply_to=reply,
            )
        )
        return {"MessageId": "fake"}

    monkeypatch.setattr(EmailService, "_send_once", send_once)
    return sent


@pytest.fixture
def manager(db):
    return make_person(db, "Grace", "Njeri", role="manager")


@pytest.fixture
def documents(db, manager):
    """One of each, ready to send: its address, number, and recipient."""
    db.add(Product(name="Premium", usd_price=Decimal("10.00"), position=1))
    db.flush()
    customer = make_customer(db, "Acme Ltd", email="pay@acme.example.com")
    vendor = make_vendor(db, "Savanna Cloud", email="bills@savanna.example.com")
    owed = make_invoice(db, customer, sent=True)
    make_expense(db, vendor)
    invoice, quote = make_invoice(db, customer), make_quote(db, customer)
    order = make_order(db, vendor, "approved")
    company = make_company(db, contact="Jane", email="jane@prospect.example.com")
    offer = make_sales_quote(
        db, manager, make_deal(db, manager, company), ("Premium", 5)
    )
    db.commit()
    sales, buys = "pay@acme.example.com", "bills@savanna.example.com"
    return {
        "invoice": (f"/invoices/{invoice.id}", invoice.invoice_reference, sales),
        "quote": (f"/quotes/{quote.id}", quote.quote_reference, sales),
        "purchase_order": (f"/purchase-orders/{order.id}", order.po_reference, buys),
        "sales_quote": (
            f"/sales-desk/quotes/{offer.id}",
            offer.quote_number,
            "jane@prospect.example.com",
        ),
        "customer_statement": (f"/customers/{customer.id}/statement", "SOA-", sales),
        "vendor_statement": (f"/vendors/{vendor.id}/statement", "VST-", buys),
        "owed": owed.invoice_reference,
    }


@pytest.fixture
def call(client, db):
    def _call(person, method, path, status=200, organisation=None, **kwargs):
        # Like a request: nothing is left over from the one before.
        db.expire_all()
        found = client.request(
            method,
            API + path,
            headers=auth_headers(person, organisation or FIRST_ORGANISATION_ID),
            **kwargs,
        )
        assert found.status_code == status, found.text
        return found.json()

    return _call


def queued(db) -> list[EmailOutbox]:
    db.expire_all()
    return db.query(EmailOutbox).order_by(EmailOutbox.created_at).all()


def pdf_text(content: bytes) -> str:
    return "\n".join(
        page.extract_text() for page in PdfReader(io.BytesIO(content)).pages
    )


# Every document, the same way


@pytest.mark.parametrize("kind", KINDS)
def test_a_document_goes_out_as_its_draft_shows(
    db, call, manager, documents, outgoing, kind
):
    path, number, recipient = documents[kind]
    draft = call(manager, "GET", f"{path}/email-draft")
    assert draft["to_email"] == recipient
    assert number in draft["subject"]
    assert outgoing.messages == [] and queued(db) == []

    result = call(manager, "POST", f"{path}/send")

    assert result["sent_to"] == recipient
    assert "sent successfully" in result["message"]
    (message,) = outgoing.messages
    assert message.recipient == recipient
    assert message.subject == draft["subject"]
    assert message.text.startswith(draft["body"].rstrip())
    ((name, content),) = message.files.items()
    assert name == draft["attachment_name"]
    assert name.startswith(number) and name.endswith(".pdf")
    assert name.removesuffix(".pdf") in pdf_text(content)

    event = db.query(AuditEvent).filter(AuditEvent.action == "emailed").one()
    assert event.actor_id == manager.id
    assert event.after["recipient"] == recipient
    assert event.after["number"] == name.removesuffix(".pdf")
    assert "body" not in event.after
    assert event.owner_profile_id == FIRST_ORGANISATION_ID


@pytest.mark.parametrize("kind", KINDS)
def test_what_was_typed_is_sent_instead(db, call, manager, documents, outgoing, kind):
    path, _, _ = documents[kind]
    call(
        manager,
        "POST",
        f"{path}/send",
        json={
            "toEmail": " accounts@elsewhere.example.com ",
            "subject": "Hello",
            "body": "<b>Karibu</b> & thanks",
            "attachPdf": False,
        },
    )
    (message,) = outgoing.messages
    assert message.recipient == "accounts@elsewhere.example.com"
    assert message.subject == "Hello"
    assert "<b>Karibu</b> & thanks" in message.text
    assert "&lt;b&gt;Karibu&lt;/b&gt; &amp; thanks" in message.html
    assert message.files == {}


@pytest.mark.parametrize("kind", KINDS)
def test_another_organisation_cannot_send_or_read_it(
    db, call, manager, documents, outgoing, kind
):
    beta = create_organisation(db, "Beta", "beta")
    join(db, manager, beta)
    path, _, _ = documents[kind]
    call(manager, "GET", f"{path}/email-draft", status=404, organisation=beta.id)
    call(manager, "GET", f"{path}/pdf", status=404, organisation=beta.id)
    call(manager, "POST", f"{path}/send", status=404, organisation=beta.id)
    assert outgoing.messages == [] and queued(db) == []


@pytest.mark.parametrize("kind", KINDS)
def test_members_send_sales_documents_and_managers_all(
    db, call, documents, outgoing, kind
):
    member = make_person(db, role="member")
    path, _, _ = documents[kind]
    status = 403 if kind in MANAGERS_ONLY else 200
    call(member, "GET", f"{path}/email-draft", status=status)
    call(member, "POST", f"{path}/send", status=status)
    assert len(outgoing.messages) == (0 if status == 403 else 1)


@pytest.mark.parametrize("kind", KINDS)
def test_a_double_click_sends_once(db, call, manager, documents, outgoing, kind):
    path, _, _ = documents[kind]
    call(manager, "POST", f"{path}/send")
    again = call(manager, "POST", f"{path}/send")
    assert "already sent" in again["message"]
    assert len(outgoing.messages) == 1
    assert len(queued(db)) == 1
    assert db.query(AuditEvent).filter(AuditEvent.action == "emailed").count() == 1


@pytest.mark.parametrize("kind", ["invoice", "customer_statement"])
def test_two_clicks_at_the_same_moment_send_once(
    db, manager, documents, outgoing, kind
):
    """Two requests in two transactions: the record's lock puts them in line."""
    path, actor = documents[kind][0].removesuffix("/statement"), manager.id
    document_id = UUID(path.rsplit("/", 1)[1])
    together = Barrier(2)

    def click() -> str:
        with (
            tenancy.organisation_scope(FIRST_ORGANISATION_ID),
            sessionmaker(bind=engine)() as session,
        ):
            user = session.get(User, actor)
            together.wait()
            if kind == "invoice":
                service = InvoiceService(session, current_user=user)
                return service.send_invoice(document_id)["message"]
            return (
                CustomerService(session, current_user=user)
                .send_statement(document_id, DocumentSendRequest())
                .result("Statement")["message"]
            )

    with ThreadPoolExecutor(2) as pool:
        messages = [job.result() for job in [pool.submit(click) for _ in range(2)]]
    assert len(outgoing.messages) == 1
    assert sum("already sent" in message for message in messages) == 1


@pytest.mark.parametrize("kind", KINDS)
def test_it_can_be_sent_again_later(db, call, manager, documents, outgoing, kind):
    path, _, _ = documents[kind]
    call(manager, "POST", f"{path}/send")
    (row,) = queued(db)
    row.created_at -= REPEAT_WINDOW
    db.commit()
    call(manager, "POST", f"{path}/send")
    assert len(outgoing.messages) == 2


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "address",
    [
        "a@acme.example.com, b@evil.example.com",
        "a@acme.example.com\r\nBcc: b@evil.example.com",
        "Acme <a@acme.example.com>",
        "not-an-address",
    ],
)
def test_only_one_real_address_is_accepted(
    db, call, manager, documents, outgoing, kind, address
):
    path, _, _ = documents[kind]
    error = call(manager, "POST", f"{path}/send", status=400, json={"toEmail": address})
    assert "valid email address" in str(error)
    assert outgoing.messages == [] and queued(db) == []


# What is written


def test_an_invoice_says_what_is_still_owed(db, call, manager, documents, outgoing):
    invoice = db.query(Invoice).filter_by(invoice_reference=documents["owed"]).one()
    pay(db, invoice, "40.00")
    db.commit()
    body = call(manager, "GET", f"/invoices/{invoice.id}/email-draft")["body"]
    assert f"attached invoice {invoice.invoice_reference} for KES 100.00." in body
    assert "Still outstanding: KES 60.00" in body
    assert f"Please quote {invoice.invoice_reference} with your payment." in body

    pay(db, invoice, "60.00")
    db.commit()
    body = call(manager, "GET", f"/invoices/{invoice.id}/email-draft")["body"]
    assert "outstanding" not in body and "Please quote" not in body


def test_a_statement_email_keeps_currencies_apart():
    month = (date(2026, 6, 1), date(2026, 6, 30))
    body = statement_body(
        name="Acme Ltd",
        period=month,
        sections=[
            StatementTotals("KES", *map(Decimal, ("0", "1500", "500", "1000"))),
            StatementTotals("USD", *map(Decimal, ("20", "30", "0", "50"))),
        ],
        charged_label="Invoiced",
        paid_label="Payments received",
        closing="Please quote account CUS-0001 with your payment.",
        sender="Priori",
    )
    assert "Balance due: KES 1,000.00\n\nOpening balance: USD 20.00" in body
    assert "Balance due: USD 50.00" in body
    assert "1,050" not in body


def test_a_statement_keeps_the_period_it_was_asked_for(
    db, call, manager, documents, outgoing
):
    path, _, _ = documents["customer_statement"]
    period = {"period_start": "2026-01-01", "period_end": "2026-03-31"}
    call(manager, "POST", f"{path}/send", params=period)
    (row,) = queued(db)
    assert (str(row.statement_start), str(row.statement_end)) == tuple(period.values())
    ((name, _),) = outgoing.messages[0].files.items()
    assert name.endswith("20260331.pdf")
    assert "1 January 2026 to 31 March 2026" in outgoing.messages[0].text


def test_a_statement_keeps_the_currency_it_was_asked_for(
    db, call, manager, documents, outgoing
):
    path, _, _ = documents["customer_statement"]
    for currency in ("KES", "USD"):
        # The same words about another currency are not a repeated click.
        call(
            manager,
            "POST",
            f"{path}/send",
            params={"currency": currency},
            json={"subject": "Your account", "body": "Attached."},
        )
    assert [row.statement_currency for row in queued(db)] == ["KES", "USD"]
    for currency, message in zip(("KES", "USD"), outgoing.messages, strict=True):
        ((name, _),) = message.files.items()
        assert name.endswith(f"-{currency}.pdf")


def test_a_line_break_in_the_subject_adds_no_header(
    db, call, manager, documents, outgoing
):
    path, _, _ = documents["invoice"]
    call(
        manager,
        "POST",
        f"{path}/send",
        json={"subject": "Hi\r\nBcc: b@evil.example.com\x00\x85x"},
    )
    assert outgoing.messages[0].subject == "Hi Bcc: b@evil.example.com x"


def test_replies_go_to_the_organisation(db, call, manager, documents, outgoing):
    db.get(OwnerProfile, FIRST_ORGANISATION_ID).email = "office@priori.example.com"
    db.commit()
    call(manager, "POST", f"{documents['invoice'][0]}/send")
    assert outgoing.messages[-1].reply_to == "office@priori.example.com"

    save_settings(db, "branding", supportEmail="help@priori.example.com")
    db.commit()
    call(manager, "POST", f"{documents['quote'][0]}/send")
    assert outgoing.messages[-1].reply_to == "help@priori.example.com"


def test_the_message_names_one_sender_recipient_and_reply_address():
    raw = EmailService._build_raw_message(
        sender="Acme\r\nBcc: x@evil.example.com <no-reply@priori.example.com>",
        recipient="pay@acme.example.com",
        subject="Invoice\r\nBcc: x@evil.example.com",
        body_html="<p>Hi</p>",
        body_text="Hi",
        attachments=[("INV-0001.pdf", b"%PDF", "application/pdf")],
        reply_to="help@priori.example.com\r\nBcc: x@evil.example.com",
    )
    message = message_from_string(raw)
    assert message["Bcc"] is None
    assert message["To"] == "pay@acme.example.com"
    assert message["Reply-To"].startswith("help@priori.example.com")


# Status


def test_sending_moves_a_draft_and_resending_changes_nothing(
    db, call, manager, documents, outgoing
):
    path, _, _ = documents["invoice"]
    before = call(manager, "GET", path)
    assert (before["status"], before["email_status"]) == ("draft", None)
    call(manager, "POST", f"{path}/send")
    first = call(manager, "GET", path)
    assert (first["status"], first["email_status"]) == ("sent", "sent")
    call(manager, "POST", f"{path}/send", json={"toEmail": "other@acme.example.com"})
    second = call(manager, "GET", path)
    assert second["sent_at"] == first["sent_at"]
    assert second["version"] == first["version"]


def test_a_purchase_order_still_needs_approval(db, call, manager, outgoing):
    order = make_order(
        db, make_vendor(db, email="bills@savanna.example.com"), "pending"
    )
    db.commit()
    call(manager, "POST", f"/purchase-orders/{order.id}/send", status=400)
    assert outgoing.messages == [] and queued(db) == []
    db.expire_all()
    assert db.get(PurchaseOrder, order.id).status == "pending"


def test_a_sales_desk_quote_is_marked_sent_and_logged(
    db, call, manager, documents, outgoing
):
    path, number, _ = documents["sales_quote"]
    call(manager, "POST", f"{path}/send")
    sent = call(manager, "GET", path)
    assert (sent["status"], sent["email_status"]) == ("sent", "sent")
    deal = call(manager, "GET", f"/deals/{sent['deal']['id']}")
    assert f"Quote {number} emailed to jane@prospect.example.com" in str(deal)

    call(manager, "POST", f"{path}/accept")
    call(manager, "POST", f"{path}/send", json={"toEmail": "boss@prospect.example.com"})
    assert call(manager, "GET", path)["status"] == "accepted"
    assert outgoing.messages[-1].recipient == "boss@prospect.example.com"


def test_a_declined_or_expired_sales_desk_quote_is_not_sent(
    db, call, manager, documents, outgoing
):
    path, number, _ = documents["sales_quote"]
    quote = db.query(SalesQuote).filter_by(quote_number=number).one()
    quote.quote_date -= timedelta(days=90)
    quote.valid_until = quote.quote_date
    db.commit()
    call(manager, "POST", f"{path}/send", status=400)
    quote.valid_until = datetime.now(UTC).date() + timedelta(days=5)
    db.commit()
    call(manager, "POST", f"{path}/mark-sent")
    call(manager, "POST", f"{path}/decline")
    call(manager, "POST", f"{path}/send", status=400)
    assert outgoing.messages == [] and queued(db) == []


def test_a_company_without_an_address_needs_one_typed(
    db, call, manager, documents, outgoing
):
    path, number, _ = documents["sales_quote"]
    quote = db.query(SalesQuote).filter_by(quote_number=number).one()
    quote.deal.company.email = None
    db.commit()
    assert call(manager, "GET", f"{path}/email-draft")["to_email"] is None
    call(manager, "POST", f"{path}/send", status=400)
    assert call(manager, "GET", path)["status"] == "draft"


# When it cannot be delivered


def test_it_is_retried_then_the_sender_is_told(
    db, call, manager, documents, outgoing, caplog
):
    path, number, _ = documents["invoice"]
    outgoing.refuse = True
    with caplog.at_level(logging.INFO):
        result = call(manager, "POST", f"{path}/send", json={"body": "Secret words"})
        assert "queued for delivery" in result["message"]
        assert call(manager, "GET", path)["email_status"] == "queued"
        for _ in range(MAX_DELIVERY_ATTEMPTS - 1):
            EmailOutboxService(db).drain(limit=1)

    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert (
        "them@acme.example.com" not in logged and "pay@acme.example.com" not in logged
    )
    assert "Secret words" not in logged and number not in logged.replace("INFO", "")

    failed = call(manager, "GET", path)
    assert (failed["status"], failed["email_status"]) == ("sent", "failed")
    dead, notice = queued(db)
    assert (dead.status, dead.attempts) == ("dead", MAX_DELIVERY_ATTEMPTS)
    assert notice.document_type == "notification"
    assert notice.recipient == manager.email
    assert number in notice.subject and "pay@acme.example.com" in notice.body_text

    outgoing.refuse = False
    EmailOutboxService(db).drain()
    assert outgoing.messages[-1].recipient == manager.email
    call(manager, "POST", f"{path}/send", json={"toEmail": "right@acme.example.com"})
    assert call(manager, "GET", path)["email_status"] == "sent"


@pytest.mark.parametrize("kind", ["invoice", "sales_quote"])
def test_a_document_cancelled_while_it_waits_is_not_sent(
    db, call, manager, documents, outgoing, kind
):
    path, number, _ = documents[kind]
    outgoing.refuse = True
    call(manager, "POST", f"{path}/send")
    if kind == "invoice":
        call(manager, "POST", f"{path}/cancel")
    else:
        quote = db.query(SalesQuote).filter_by(quote_number=number).one()
        quote.status = SalesQuoteStatus.DECLINED
        db.commit()

    outgoing.refuse = False
    outgoing.messages.clear()
    counts = EmailOutboxService(db).drain()
    assert (counts["processed"], counts["canceled"], counts["dead"]) == (1, 1, 0)
    assert outgoing.messages == []
    # Nothing is left to try, and nobody is told it failed.
    assert [row.status for row in queued(db)] == ["canceled"]
    assert call(manager, "GET", path)["email_status"] is None
    assert EmailOutboxService(db).drain()["processed"] == 0


def test_a_notice_that_fails_makes_no_other(db, call, manager, documents, outgoing):
    outgoing.refuse = True
    call(manager, "POST", f"{documents['invoice'][0]}/send")
    for _ in range(3 * MAX_DELIVERY_ATTEMPTS):
        EmailOutboxService(db).drain()
    assert [row.status for row in queued(db)] == ["dead", "dead"]


def test_someone_who_has_left_is_not_told(db, call, manager, documents, outgoing):
    outgoing.refuse = True
    call(manager, "POST", f"{documents['invoice'][0]}/send")
    manager.is_active = False
    db.commit()
    for _ in range(MAX_DELIVERY_ATTEMPTS):
        EmailOutboxService(db).drain()
    assert [row.status for row in queued(db)] == ["dead"]


def test_two_processes_never_send_the_same_email(
    db, call, manager, documents, outgoing
):
    """While one is sending, the scheduler finds nothing to do."""
    results = []

    def drain_elsewhere():
        outgoing.during = None
        with sessionmaker(bind=engine)() as other:
            results.append(EmailOutboxService(other).drain())

    outgoing.during = drain_elsewhere
    call(manager, "POST", f"{documents['invoice'][0]}/send")
    assert results[0]["processed"] == 0
    assert len(outgoing.messages) == 1


def test_an_interrupted_attempt_is_taken_up_again(
    db, call, manager, documents, outgoing
):
    outgoing.refuse = True
    call(manager, "POST", f"{documents['invoice'][0]}/send")
    outgoing.refuse = False
    (row,) = queued(db)
    row.claimed_until = datetime.now(UTC) + CLAIM_TIME
    db.commit()
    assert EmailOutboxService(db).drain()["processed"] == 0
    row.claimed_until = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert EmailOutboxService(db).drain()["delivered"] == 1


def test_the_scheduler_sends_each_organisations_own(
    db, call, manager, documents, outgoing
):
    """Its document, its letterhead, its name and its reply address."""
    beta = create_organisation(db, "Beta Traders", "beta")
    beta.email = "office@beta.example.com"
    join(db, manager, beta)
    with tenancy.organisation_scope(beta.id, db):
        invoice = make_invoice(
            db,
            make_customer(db, "Beta Customer", email="pay@beta-customer.example.com"),
        )
        path = f"/invoices/{invoice.id}"
        db.commit()
    outgoing.refuse = True
    call(manager, "POST", f"{path}/send", organisation=beta.id)
    call(manager, "POST", f"{documents['invoice'][0]}/send")
    outgoing.refuse = False

    assert EmailOutboxService(db).drain()["delivered"] == 2
    ours, theirs = outgoing.messages
    assert ours.recipient == "pay@beta-customer.example.com"
    assert ours.reply_to == "office@beta.example.com"
    assert "Beta Traders" in ours.subject
    (content,) = ours.files.values()
    assert "Beta Customer" in pdf_text(content)
    assert "Acme Ltd" not in pdf_text(content)
    assert theirs.recipient == "pay@acme.example.com"


# Limits


def test_one_person_can_only_send_so_many(
    db, call, manager, documents, outgoing, monkeypatch
):
    monkeypatch.setattr(settings, "DOCUMENT_EMAILS_PER_HOUR_PERSON", 1)
    call(manager, "POST", f"{documents['customer_statement'][0]}/send")
    path = documents["invoice"][0]
    call(manager, "POST", f"{path}/send", status=429)
    db.rollback()
    assert call(manager, "GET", path)["status"] == "draft"
    call(make_person(db, role="manager"), "POST", f"{path}/send")


def test_nothing_real_is_sent_outside_a_deployment(monkeypatch):
    monkeypatch.setattr(settings, "AWS_ACCESS_KEY_ID", "a-key")
    for environment in ("development", "test"):
        monkeypatch.setattr(settings, "ENVIRONMENT", environment)
        service = EmailService()
        service._client_instance = None
        monkeypatch.setattr(
            email_module.boto3, "client", lambda *a, **k: pytest.fail("real client")
        )
        service.send_document_email("pay@acme.example.com", "Subject", "Body")
