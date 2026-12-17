"""Taking back a payment that was recorded by mistake.

Payments are never edited or deleted. A wrong one is voided: it stays in the
history with the reason and counts nowhere, in any period. Whatever adds
payments up filters on ``counts``. Customer and vendor payments share this.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import CheckConstraint, ColumnElement, DateTime, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.common.audit import record_audit_event, status_value
from app.common.exceptions import BadRequestException, NotFoundException


class Voidable:
    """The columns of a payment that can be voided."""

    voided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it was voided. A voided payment counts nowhere",
    )

    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who voided this payment",
    )

    void_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Why it was voided",
    )

    @hybrid_property
    def counts(self) -> bool:
        """Whether it counts towards its document: it has not been voided."""
        return self.voided_at is None

    @counts.inplace.expression
    @classmethod
    def _counts_expression(cls) -> ColumnElement[bool]:
        return cls.voided_at.is_(None)


def void_check(table: str) -> CheckConstraint:
    """A voided payment has a reason, and only a voided one does."""
    return CheckConstraint(
        "(voided_at IS NULL) = (void_reason IS NULL)",
        name=f"ck_{table}_void_has_reason",
    )


class PaymentState(StrEnum):
    """Which payments a list shows."""

    RECORDED = "recorded"
    VOIDED = "voided"
    ALL = "all"


class PaymentVoid(BaseModel):
    """Why a payment is voided. It is kept with the payment."""

    reason: str = Field(
        ..., max_length=500, description="What was wrong with the payment"
    )

    @field_validator("reason")
    @classmethod
    def _required(cls, value: str) -> str:
        if not (reason := value.strip()):
            raise ValueError("Say why the payment is voided.")
        return reason


class VoidDetails(BaseModel):
    """What a payment's response says about it being voided."""

    voided_at: datetime | None = Field(
        None, description="When it was voided. A voided payment counts nowhere"
    )
    voided_by: uuid.UUID | None = None
    void_reason: str | None = None


def mark_voided(
    db: Session,
    payment_id: uuid.UUID,
    of_document: ColumnElement[bool],
    *,
    model: type[Any],
    noun: str,
    reason: str,
    actor_id: uuid.UUID | None,
) -> Any:
    """Void a payment of a document whose row the caller has locked.

    It is read after that lock, so a payment is never voided twice. The caller
    then works out what the document owes.
    """
    payment = (
        db.query(model)
        .filter(model.id == payment_id, of_document)
        .populate_existing()
        .first()
    )
    if payment is None:
        raise NotFoundException(
            detail=f"Payment '{payment_id}' not found on this {noun}",
            resource="payment",
        )
    if not payment.counts:
        raise BadRequestException(
            detail="This payment is already voided.", field="payment_id"
        )
    payment.voided_at = datetime.now(UTC)
    payment.voided_by = actor_id
    payment.void_reason = reason
    return payment


def audit_void(db: Session, payment: Any, document: Any, noun: str) -> None:
    """Record it in the audit trail, with what the document now owes."""
    record_audit_event(
        db,
        actor_id=payment.voided_by,
        entity_type=noun,
        entity_id=document.id,
        action="payment_voided",
        before={
            "payment_id": str(payment.id),
            "payment_number": payment.payment_number,
            "amount": str(payment.amount),
        },
        after={
            "reason": payment.void_reason,
            "new_balance": str(document.balance_due),
            "new_status": status_value(document.status),
        },
    )
