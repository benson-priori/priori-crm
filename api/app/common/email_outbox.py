"""Transactional email outbox.

Document emails are enqueued in the SAME database transaction as the
business-state change they announce (e.g. invoice DRAFT -> SENT), so a
delivery failure can never silently lose the email: the queued row is the
durable record, retried by the drainer until delivered or dead-lettered.

Delivery surface:
- ``EmailOutboxService.deliver_now`` — best-effort immediate delivery of one
  row, used by the send endpoints right after the locked phase commits, so
  the happy-path UX stays synchronous.
- ``EmailOutboxService.drain`` — batch retry of pending/failed rows, exposed
  as ``POST /internal/email-outbox/drain`` (X-Internal-Secret).

Scheduling: one external scheduler (GitLab scheduled pipeline /
k8s CronJob / cron + curl) should periodically call the internal job
endpoints: ``/invoices/internal/transition-overdue``,
``/auth/internal/purge-otps`` and
``/internal/email-outbox/drain``. Alert if a job has not run in its window.

An email is claimed before it is sent, so two drainers, or a drainer and the
request that queued it, never send the same one. A claim lapses after
``CLAIM_TIME``, which frees an email whose process died half way.

When the last attempt fails, the person who sent the document is told.

PDF attachments are rendered at delivery time from the document
reference (``document_type`` + ``document_id``) using the existing
per-module PDF renderers, so the locked send phase does no PDF work and
every retry attaches fresh bytes.
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    and_,
    case,
    null,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import (
    Mapped,
    MappedSQLExpression,
    Session,
    column_property,
    mapped_column,
)

from app.common.database import Base
from app.common.tenancy import OrganisationStamped

logger = logging.getLogger(__name__)

#: Delivery attempts before a message is dead-lettered.
MAX_DELIVERY_ATTEMPTS = 5

#: How long one attempt may take before another may start.
CLAIM_TIME = timedelta(minutes=10)


class EmailedDocument(StrEnum):
    """The documents that can be emailed."""

    INVOICE = "invoice"
    QUOTE = "quote"
    PURCHASE_ORDER = "purchase_order"
    SALES_QUOTE = "sales_quote"
    CUSTOMER_STATEMENT = "customer_statement"
    VENDOR_STATEMENT = "vendor_statement"


#: The page a notice about a failed email links to.
_PAGES = {
    EmailedDocument.INVOICE: "/invoices",
    EmailedDocument.QUOTE: "/quotes",
    EmailedDocument.PURCHASE_ORDER: "/purchase-orders",
    EmailedDocument.SALES_QUOTE: "/sales-desk/quotes",
    EmailedDocument.CUSTOMER_STATEMENT: "/customers",
    EmailedDocument.VENDOR_STATEMENT: "/vendors",
}


class EmailStatus(StrEnum):
    """How the last email of a document did, as people see it."""

    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"


class EmailOutboxStatus:
    """Lifecycle of an outbox row."""

    PENDING = "pending"  # enqueued, not yet attempted
    SENT = "sent"  # delivered
    FAILED = "failed"  # transient failure; drainer will retry
    DEAD = "dead"  # attempts exhausted; needs operator attention
    CANCELED = "canceled"  # its document was cancelled first; never sent


class EmailOutbox(OrganisationStamped, Base):
    """One queued outbound email, written in-transaction with its trigger."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        Index("ix_email_outbox_document", "document_type", "document_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)

    document_type: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment=("What the email is about (an EmailedDocument), or 'notification'"),
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    attach_pdf: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    statement_start: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="First day of an attached statement"
    )
    statement_end: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="Last day of an attached statement"
    )
    statement_currency: Mapped[str | None] = mapped_column(
        String(3),
        nullable=True,
        comment="The one currency of an attached statement; null has them all",
    )
    sent_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Who sent the document, told if it cannot be delivered",
    )

    status: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=EmailOutboxStatus.PENDING,
        server_default=text("'pending'"),
        index=True,
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    claimed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Set while an attempt is under way",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def __repr__(self) -> str:
        return (
            f"<EmailOutbox(id={self.id}, status={self.status}, "
            f"attempts={self.attempts})>"
        )


def email_status_of(
    kind: EmailedDocument, document_id: Any
) -> MappedSQLExpression[str | None]:
    """The ``email_status`` of a document model: how its last email did."""
    return column_property(
        select(
            case(
                (EmailOutbox.status == EmailOutboxStatus.SENT, EmailStatus.SENT.value),
                (
                    EmailOutbox.status == EmailOutboxStatus.DEAD,
                    EmailStatus.FAILED.value,
                ),
                (EmailOutbox.status == EmailOutboxStatus.CANCELED, null()),
                else_=EmailStatus.QUEUED.value,
            )
        )
        .where(
            EmailOutbox.document_type == kind.value,
            EmailOutbox.document_id == document_id,
        )
        .order_by(EmailOutbox.created_at.desc())
        .limit(1)
        .correlate_except(EmailOutbox)
        .scalar_subquery()
    )


class EmailOutboxService:
    """Enqueue and deliver outbox rows.

    Delivery commits its own bookkeeping (attempts / last_error / status)
    so a failed attempt is durable even when the surrounding request later
    rolls back — the queue is the source of truth for delivery state.
    """

    def __init__(self, db: Session) -> None:
        self._db = db

    def enqueue(
        self,
        *,
        recipient: str,
        subject: str,
        body_text: str,
        document_type: str | None = None,
        document_id: uuid.UUID | None = None,
        attach_pdf: bool = False,
        statement_start: date | None = None,
        statement_end: date | None = None,
        statement_currency: str | None = None,
        sent_by_id: uuid.UUID | None = None,
    ) -> EmailOutbox:
        """Queue an email. Flushes only — the caller owns the commit, so the
        row becomes durable atomically with the caller's state change."""
        row = EmailOutbox(
            recipient=recipient,
            subject=subject,
            body_text=body_text,
            document_type=document_type,
            document_id=document_id,
            attach_pdf=attach_pdf,
            statement_start=statement_start,
            statement_end=statement_end,
            statement_currency=statement_currency,
            sent_by_id=sent_by_id,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def deliver_now(self, outbox_id: uuid.UUID) -> bool:
        """Best-effort immediate delivery of one queued row.

        Returns True when the row is (already) delivered. Failures are
        recorded on the row and NOT propagated: durability comes from the
        queue, the caller only needs to know whether to say 'sent' or
        'queued for retry'.
        """
        row = self._claim(outbox_id)
        if row is not None:
            return self._attempt(row)
        row = self._db.get(EmailOutbox, outbox_id)
        if row is None:
            logger.error("Outbox row %s not found for immediate delivery", outbox_id)
        return row is not None and row.status == EmailOutboxStatus.SENT

    def drain(self, limit: int = 50) -> dict[str, int]:
        """Retry queued/failed rows, oldest first (scheduler entry point).

        Each is claimed on its own, so several drainers can run at once.
        """
        waiting = self._db.scalars(
            select(EmailOutbox.id)
            .where(self._is_free())
            .order_by(EmailOutbox.created_at)
            .limit(limit)
        ).all()

        counts = dict.fromkeys(
            ("processed", "delivered", "failed", "dead", "canceled"), 0
        )
        for outbox_id in waiting:
            row = self._claim(outbox_id)
            if row is None:
                continue
            counts["processed"] += 1
            if self._attempt(row):
                counts["delivered"] += 1
            elif row.status == EmailOutboxStatus.DEAD:
                counts["dead"] += 1
            elif row.status == EmailOutboxStatus.CANCELED:
                counts["canceled"] += 1
            else:
                counts["failed"] += 1

        logger.info("Email outbox drained", extra=counts)
        return counts

    @staticmethod
    def _is_free() -> Any:
        """Waiting to be sent, with no attempt under way."""
        return and_(
            EmailOutbox.status.in_(
                [EmailOutboxStatus.PENDING, EmailOutboxStatus.FAILED]
            ),
            or_(
                EmailOutbox.claimed_until.is_(None),
                EmailOutbox.claimed_until < datetime.now(UTC),
            ),
        )

    def _claim(self, outbox_id: uuid.UUID) -> EmailOutbox | None:
        """Take one email to send, unless it is sent or someone else has it.

        The attempt is counted here, before it starts, so an email that kills
        the process is not tried for ever.
        """
        claimed = self._db.execute(
            update(EmailOutbox)
            .where(EmailOutbox.id == outbox_id, self._is_free())
            .values(
                attempts=EmailOutbox.attempts + 1,
                claimed_until=datetime.now(UTC) + CLAIM_TIME,
            )
            .returning(EmailOutbox.id)
            .execution_options(synchronize_session=False)
        ).scalar()
        self._db.commit()
        if claimed is None:
            return None
        return self._db.get(EmailOutbox, claimed, populate_existing=True)

    # Dead-letter queue (operator tooling)

    def list_dead(self, limit: int = 50) -> list[dict]:
        """Inspect dead-lettered rows (operator entry point).

        Returns the oldest ``limit`` rows whose delivery attempts are
        exhausted, with enough context (recipient, subject, attempts,
        last_error) to diagnose the failure without touching the database.
        """
        rows = (
            self._db.query(EmailOutbox)
            .filter(EmailOutbox.status == EmailOutboxStatus.DEAD)
            .order_by(EmailOutbox.created_at)
            .limit(limit)
            .all()
        )
        return [
            {
                "id": str(row.id),
                "recipient": row.recipient,
                "subject": row.subject,
                "document_type": row.document_type,
                "document_id": str(row.document_id) if row.document_id else None,
                "attempts": row.attempts,
                "last_error": row.last_error,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]

    def requeue_dead(
        self,
        outbox_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> dict[str, int]:
        """Return dead-lettered rows to the retry queue (operator action).

        Resets status to FAILED with a fresh attempt budget so the drainer
        picks the rows up again — use only after the delivery root cause
        has been fixed. Targets one row when ``outbox_id`` is given, else
        the oldest ``limit`` dead rows. ``SKIP LOCKED`` keeps a concurrent
        drainer from racing the requeue.
        """
        query = self._db.query(EmailOutbox).filter(
            EmailOutbox.status == EmailOutboxStatus.DEAD
        )
        if outbox_id is not None:
            query = query.filter(EmailOutbox.id == outbox_id)
        rows = (
            query.order_by(EmailOutbox.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
            .all()
        )
        for row in rows:
            row.status = EmailOutboxStatus.FAILED
            row.attempts = 0
            row.last_error = None
            row.claimed_until = None
        self._db.commit()
        logger.info(
            "Email outbox dead rows requeued",
            extra={"requeued": len(rows)},
        )
        return {"requeued": len(rows)}

    # Internals

    def _attempt(self, row: EmailOutbox) -> bool:
        """One delivery attempt, in the organisation the email belongs to.

        The drainer runs outside any organisation; the email's branding and
        its document attachment both come from the row's organisation.
        """
        from app.common import tenancy

        organisation = row.owner_profile_id
        if organisation is None or tenancy.organisation_id(self._db) == organisation:
            return self._attempt_in_scope(row)
        with tenancy.organisation_scope(organisation, self._db):
            return self._attempt_in_scope(row)

    def _attempt_in_scope(self, row: EmailOutbox) -> bool:
        """One delivery attempt with durable bookkeeping."""
        from app.common import tenancy
        from app.lib.email import email_service
        from app.modules.settings import cache

        try:
            if row.attempts > MAX_DELIVERY_ATTEMPTS:
                raise RuntimeError("The last attempt was interrupted.")
            if tenancy.organisation_id(self._db) is not None:
                # The scheduler's worker may hold settings changed since.
                cache.load(self._db)
            if self._is_withdrawn(row):
                return self._drop(row)
            email_service.send_document_email(
                recipient=row.recipient,
                subject=row.subject,
                body_text=row.body_text,
                attachments=self._build_attachments(row),
            )
        except Exception as exc:
            self._record_failure(row, exc)
            return False

        row.status = EmailOutboxStatus.SENT
        row.sent_at = datetime.now(UTC)
        row.last_error = None
        row.claimed_until = None
        self._db.commit()
        return True

    def _is_withdrawn(self, row: EmailOutbox) -> bool:
        """Whether its document was cancelled or declined since it was queued."""
        from app.constants.enums import (
            InvoiceStatus,
            PurchaseOrderStatus,
            SalesQuoteStatus,
        )
        from app.modules.invoices.models import Invoice
        from app.modules.purchase_orders.models import PurchaseOrder
        from app.modules.sales_quotes.models import SalesQuote

        withdrawn: dict[str | None, tuple[Any, str]] = {
            EmailedDocument.INVOICE: (Invoice, InvoiceStatus.CANCELED),
            EmailedDocument.PURCHASE_ORDER: (
                PurchaseOrder,
                PurchaseOrderStatus.CANCELED,
            ),
            EmailedDocument.SALES_QUOTE: (SalesQuote, SalesQuoteStatus.DECLINED),
        }
        if row.document_type not in withdrawn:
            return False
        model, status = withdrawn[row.document_type]
        document = self._db.get(model, row.document_id, populate_existing=True)
        return document is not None and document.status == status

    def _drop(self, row: EmailOutbox) -> bool:
        """Leave it unsent for good. Whoever cancelled the document knows why."""
        row.status = EmailOutboxStatus.CANCELED
        row.last_error = None
        row.claimed_until = None
        self._db.commit()
        return False

    def _record_failure(self, row: EmailOutbox, exc: Exception) -> None:
        from app.common.exceptions import EmailDeliveryException

        # A failed query leaves the transaction unusable.
        self._db.rollback()
        row.last_error = str(exc)[:2000]
        row.claimed_until = None
        row.status = (
            EmailOutboxStatus.DEAD
            if row.attempts >= MAX_DELIVERY_ATTEMPTS
            else EmailOutboxStatus.FAILED
        )
        self._db.commit()
        # A provider's message can quote the address, so it stays on the row.
        from_provider = isinstance(exc, EmailDeliveryException)
        logger.error(
            "Email outbox delivery failed",
            exc_info=None if from_provider else exc,
            extra={
                "outbox_id": str(row.id),
                "attempts": row.attempts,
                "status": row.status,
                "error_type": type(exc).__name__,
            },
        )
        if row.status == EmailOutboxStatus.DEAD:
            self._tell_sender(row)

    def _tell_sender(self, row: EmailOutbox) -> None:
        """Tell the person who sent the document that it did not arrive.

        A notification has no sender, so a failed one tells nobody.
        """
        from app.common import notifications

        if row.sent_by_id is None or row.document_type is None:
            return
        outbox_id = row.id
        try:
            person = notifications.active_member(self._db, row.sent_by_id)
            if person is None:
                return
            notifications.notify(
                self._db,
                person,
                subject=f"Not delivered: {row.subject}"[:500],
                lines=[
                    f'Your email "{row.subject}" to {row.recipient} could not be '
                    f"delivered after {row.attempts} attempts.",
                    "Check the address and send it again.",
                ],
                path=_PAGES[EmailedDocument(row.document_type)],
            )
            self._db.commit()
        except Exception:
            # The failure itself is recorded already.
            self._db.rollback()
            logger.exception(
                "Could not notify the sender", extra={"outbox_id": str(outbox_id)}
            )

    def _build_attachments(
        self, row: EmailOutbox
    ) -> list[tuple[str, bytes, str]] | None:
        """Render the document PDF at delivery time, named by its number."""
        if not row.attach_pdf or row.document_type is None or row.document_id is None:
            return None
        from app.common.downloads import PDF_MEDIA_TYPE, pdf_file_name

        content, number = self._render(
            EmailedDocument(row.document_type),
            row.document_id,
            (row.statement_start, row.statement_end),
            row.statement_currency,
        )
        return [(pdf_file_name(number), content, PDF_MEDIA_TYPE)]

    def _render(
        self,
        kind: EmailedDocument,
        document_id: uuid.UUID,
        period: tuple[date | None, date | None],
        currency: str | None,
    ) -> tuple[bytes, str]:
        """The PDF of the document and its number."""
        from app.modules.customers.service import CustomerService
        from app.modules.invoices.service import InvoiceService
        from app.modules.purchase_orders.service import PurchaseOrderService
        from app.modules.quotes.service import QuoteService
        from app.modules.sales_quotes.service import SalesQuoteService
        from app.modules.vendors.service import VendorService

        db = self._db
        match kind:
            case EmailedDocument.INVOICE:
                pdf, invoice = InvoiceService(db).generate_pdf_for_download(document_id)
                return pdf, invoice.invoice_reference
            case EmailedDocument.QUOTE:
                pdf, quote = QuoteService(db).generate_pdf_for_download(document_id)
                return pdf, quote.quote_reference
            case EmailedDocument.PURCHASE_ORDER:
                pdf, order = PurchaseOrderService(db).generate_pdf_for_download(
                    document_id
                )
                return pdf, order.po_reference
            case EmailedDocument.SALES_QUOTE:
                pdf, offer = SalesQuoteService(db).generate_pdf_for_download(
                    document_id
                )
                return pdf, offer.quote_number
            case EmailedDocument.CUSTOMER_STATEMENT:
                pdf, account = CustomerService(db).generate_statement_pdf(
                    document_id, *period, currency=currency
                )
                return pdf, account.statement_number
            case EmailedDocument.VENDOR_STATEMENT:
                pdf, bills = VendorService(db).generate_statement_pdf(
                    document_id, *period, currency=currency
                )
                return pdf, bills.statement_number
