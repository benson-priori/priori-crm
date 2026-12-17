"""One way to email a document, whatever the document is.

Invoices, quotes, purchase orders, Sales Desk quotes and statements all go
through :class:`DocumentMailer`:

1. The owning service locks the record, checks that it may be sent and moves
   its status. :meth:`DocumentMailer.queue` adds the email and its audit record
   to the same transaction, which the caller commits.
2. :meth:`DocumentMailer.deliver` tries once, with no lock held. The scheduler
   retries what fails (see ``email_outbox``).

The record's lock also makes a double click harmless: the second request waits,
then finds the email the first one queued.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from typing import Any

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.common import tenancy
from app.common.audit import record_audit_event
from app.common.email_outbox import (
    EmailedDocument,
    EmailOutbox,
    EmailOutboxService,
    EmailOutboxStatus,
)
from app.common.exceptions import BadRequestException, RateLimitException
from app.common.rate_limit_store import RateLimitStore, build_rate_limit_store
from app.lib.config import settings
from app.lib.email import one_line

#: The same email about the same document within this time is a repeated click.
REPEAT_WINDOW = timedelta(minutes=1)

_HOUR = 3600

#: Statements are about a customer or vendor, which is what the audit names.
_AUDITED_AS = {
    EmailedDocument.CUSTOMER_STATEMENT: "customer",
    EmailedDocument.VENDOR_STATEMENT: "vendor",
}


class DocumentSendRequest(BaseModel):
    """What to send. Anything left out is filled in as the draft shows it."""

    to_email: str | None = Field(
        None,
        max_length=254,
        alias="toEmail",
        description="One address (default: the one on record)",
    )
    subject: str | None = Field(
        None, max_length=200, description="Email subject (written when left out)"
    )
    body: str | None = Field(
        None, max_length=5000, description="Plain-text message (written when left out)"
    )
    attach_pdf: bool = Field(
        default=True, alias="attachPdf", description="Attach the document as a PDF"
    )

    model_config = {"populate_by_name": True}


class DocumentSendResponse(BaseModel):
    sent_to: str
    sent_at: datetime
    message: str = Field(
        description="Sent, queued for another try, or already sent a moment ago"
    )


class DocumentEmailDraft(BaseModel):
    """The email as it would be sent now, to check and change first."""

    to_email: str | None = Field(description="Null when there is no address on record")
    subject: str
    body: str
    attachment_name: str


@dataclass(frozen=True)
class SentEmail:
    """What became of a request to send."""

    outbox_id: uuid.UUID
    recipient: str
    sent_at: datetime
    delivered: bool
    repeated: bool
    last_error: str | None

    def result(self, noun: str) -> dict[str, Any]:
        """The fields of a ``DocumentSendResponse``."""
        if self.repeated:
            message = f"{noun} was already sent to this address a moment ago"
        elif self.delivered:
            message = f"{noun} sent successfully"
        else:
            message = (
                f"{noun} queued for delivery; the first attempt failed "
                "and will be retried automatically"
            )
        return {
            "sent_to": self.recipient,
            "sent_at": self.sent_at,
            "message": message,
        }


@dataclass(frozen=True)
class StatementTotals:
    """One currency of a statement, as its email sums it up."""

    currency: str
    opening: Decimal
    charged: Decimal
    paid: Decimal
    due: Decimal


@lru_cache(maxsize=1)
def _send_limit_store() -> RateLimitStore:
    """Counts emails sent, in the same backend as the request rate limiter."""
    return build_rate_limit_store(
        backend=settings.RATE_LIMIT_BACKEND, redis_url=settings.REDIS_URL
    )


def recipient_address(typed: str | None, on_record: str | None, who: str) -> str:
    """The one address to send to: what was typed, else the one on record."""
    address = (typed or on_record or "").strip()
    if not address:
        raise BadRequestException(
            detail=f"This {who} has no email address on record. Enter one to send to.",
            field="to_email",
        )
    try:
        valid = validate_email(
            address,
            check_deliverability=False,
            allow_smtputf8=False,
            test_environment=not settings.is_production,
        )
    except EmailNotValidError as exc:
        raise BadRequestException(
            detail="Enter one valid email address.", field="to_email"
        ) from exc
    return valid.ascii_email or valid.normalized


class DocumentMailer:
    """Queue and send the email of one document."""

    def __init__(self, db: Session, actor_id: uuid.UUID | None = None) -> None:
        self._db = db
        self._actor_id = actor_id

    def queue(
        self,
        kind: EmailedDocument,
        document_id: uuid.UUID,
        *,
        number: str,
        recipient: str,
        subject: str,
        body: str,
        attach_pdf: bool,
        period: tuple[date, date] | None = None,
        currency: str | None = None,
    ) -> tuple[EmailOutbox, bool]:
        """Add the email to the caller's transaction.

        The caller holds the lock on the record and commits. The flag is true
        when this is a repeated click, and the email is then the earlier one.
        """
        start, end = period or (None, None)
        content: dict[str, Any] = {
            "recipient": recipient,
            "subject": one_line(subject),
            "body_text": body.replace("\x00", ""),
            "attach_pdf": attach_pdf,
            "statement_start": start,
            "statement_end": end,
            "statement_currency": currency,
        }
        earlier = (
            self._db.query(EmailOutbox)
            .filter_by(
                owner_profile_id=tenancy.require_organisation_id(self._db),
                document_type=kind.value,
                document_id=document_id,
                **content,
            )
            .filter(
                EmailOutbox.status.not_in(
                    [EmailOutboxStatus.DEAD, EmailOutboxStatus.CANCELED]
                ),
                EmailOutbox.created_at > datetime.now(UTC) - REPEAT_WINDOW,
            )
            .order_by(EmailOutbox.created_at.desc())
            .first()
        )
        if earlier is not None:
            return earlier, True

        self._enforce_limits()
        row = EmailOutboxService(self._db).enqueue(
            document_type=kind.value,
            document_id=document_id,
            sent_by_id=self._actor_id,
            **content,
        )
        after = {
            "number": number,
            "recipient": recipient,
            "subject": row.subject,
            "attached": attach_pdf,
        }
        if start and end:
            after["period"] = f"{start.isoformat()} to {end.isoformat()}"
        if currency:
            after["currency"] = currency
        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type=_AUDITED_AS.get(kind, kind.value),
            entity_id=document_id,
            action="emailed",
            after=after,
        )
        return row, False

    def _enforce_limits(self) -> None:
        """Cap what one person, and one organisation, can send in an hour."""
        organisation = tenancy.require_organisation_id(self._db)
        limits = {
            f"email:org:{organisation}": settings.DOCUMENT_EMAILS_PER_HOUR_ORGANISATION
        }
        if self._actor_id is not None:
            person = f"email:user:{organisation}:{self._actor_id}"
            # First, so one person over their limit does not use up everyone's.
            limits = {person: settings.DOCUMENT_EMAILS_PER_HOUR_PERSON, **limits}
        for key, limit in limits.items():
            result = _send_limit_store().hit(key, limit, _HOUR)
            if not result.allowed:
                raise RateLimitException(
                    detail="Too many emails were sent in the last hour. "
                    "Please try again later.",
                    retry_after=result.retry_after,
                )

    def deliver(self, row: EmailOutbox, *, repeated: bool = False) -> SentEmail:
        """Try to send a committed email now. Failing is not an error: the
        outbox tries again, and the result says so."""
        outbox_id, recipient, queued_at = row.id, row.recipient, row.created_at
        delivered = not repeated and EmailOutboxService(self._db).deliver_now(outbox_id)
        return SentEmail(
            outbox_id=outbox_id,
            recipient=recipient,
            sent_at=queued_at,
            delivered=delivered,
            repeated=repeated,
            last_error=None if delivered else row.last_error,
        )

    def send_statement(
        self,
        kind: EmailedDocument,
        party: Any,
        draft: DocumentEmailDraft,
        request: DocumentSendRequest,
        *,
        number: str,
        period: tuple[date, date],
        who: str,
        currency: str | None = None,
    ) -> SentEmail:
        """Email the statement of ``party``, a customer or vendor. It has no
        status of its own, so the lock is only there for repeated clicks."""
        recipient = recipient_address(request.to_email, draft.to_email, who)
        model = type(party)
        self._db.query(model.id).filter(model.id == party.id).with_for_update().one()
        row, repeated = self.queue(
            kind,
            party.id,
            number=number,
            recipient=recipient,
            subject=request.subject or draft.subject,
            body=request.body or draft.body,
            attach_pdf=request.attach_pdf,
            period=period,
            currency=currency,
        )
        self._db.commit()
        return self.deliver(row, repeated=repeated)


def amount(currency: str, value: Decimal) -> str:
    """Money as an email writes it: ``KES 1,000.00``."""
    return f"{currency} {value:,.2f}"


def long_day(value: date) -> str:
    return f"{value.day} {value:%B %Y}"


def statement_body(
    *,
    name: str,
    period: tuple[date, date],
    sections: list[StatementTotals],
    charged_label: str,
    paid_label: str,
    closing: str,
    sender: str,
) -> str:
    """The message that goes with a statement: the totals of each currency."""
    start, end = period
    parts = [
        f"Dear {name},",
        "Please find attached your statement of account for "
        f"{long_day(start)} to {long_day(end)}.",
    ]
    for section in sections:
        rows = (
            ("Opening balance", section.opening),
            (charged_label, section.charged),
            (paid_label, section.paid),
            ("Balance due", section.due),
        )
        parts.append(
            "\n".join(
                f"{label}: {amount(section.currency, value)}" for label, value in rows
            )
        )
    parts += [closing, f"Best regards,\n{sender}"]
    return "\n\n".join(parts) + "\n"
