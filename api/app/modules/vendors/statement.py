"""The vendor statement of account (handoff §5.2): data, PDF and Excel.

Mirrors the customer statement. Debits are the vendor's bills, which here are
expenses; credits are the payments on them. Purchase orders are commitments
and never appear.
"""

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session, contains_eager, lazyload

from app.common.exceptions import AppException
from app.common.reporting_time import reporting_date
from app.common.statement import (
    CreditEntry,
    DebitEntry,
    OpenItem,
    StatementGenerator,
    StatementRange,
    open_position,
    resolve_statement_period,
    statement_number,
)
from app.constants.enums import PaymentMethod
from app.modules.customers.schemas import StatementAgeing
from app.modules.expenses.models import Expense, ExpensePayment
from app.modules.vendors.models import Vendor
from app.modules.vendors.schemas import (
    OutstandingExpense,
    VendorResponse,
    VendorStatement,
    VendorStatementSummary,
    VendorStatementTransaction,
)

logger = logging.getLogger(__name__)


def vendor_statement(
    db: Session,
    vendor: Vendor,
    period_start: date | None = None,
    period_end: date | None = None,
    preset: StatementRange | None = None,
    currency: str | None = None,
) -> VendorStatement:
    """Statement of account for a vendor in one currency, their own by default.

    A vendor has one currency. Those from before that rule may have expenses
    in another, and each currency is an account of its own.

    See ``resolve_statement_period`` for how the period is chosen.
    """
    currency = currency or vendor.currency
    on_statement = _on_statement(vendor, currency)
    start, end = resolve_statement_period(
        preset,
        period_start,
        period_end,
        first_activity=lambda end: _first_activity(db, vendor, on_statement, end),
    )
    expenses = {
        str(expense.id): expense
        for expense in db.query(Expense)
        .options(lazyload("*"))
        .filter(*on_statement, Expense.expense_date.between(start, end))
        .order_by(Expense.expense_date, Expense.expense_reference)
    }
    payments = {
        str(payment.id): payment
        for payment in db.query(ExpensePayment)
        .join(ExpensePayment.expense)
        .options(contains_eager(ExpensePayment.expense).lazyload("*"))
        .filter(
            *on_statement,
            ExpensePayment.counts,
            ExpensePayment.payment_date.between(start, end),
        )
        .order_by(
            ExpensePayment.payment_date,
            ExpensePayment.payment_number,
            ExpensePayment.id,
        )
    }
    rows, totals = StatementGenerator.generate(
        opening_balance=_balance_before(db, on_statement, start),
        period_start=start,
        debits=[
            DebitEntry(
                date=expense.expense_date,
                description=f"Expense {expense.expense_reference}",
                amount=expense.total_due,
                source_type="expense",
                source_id=source_id,
                reference=expense.expense_reference,
                detail=_bill_summary(expense),
            )
            for source_id, expense in expenses.items()
        ],
        credits=[
            CreditEntry(
                date=payment.payment_date,
                description=(
                    f"Payment Made — {currency} {payment.amount} "
                    f"for {payment.expense.expense_reference}"
                ),
                amount=payment.amount,
                source_type="expense_payment",
                source_id=source_id,
                reference=payment.payment_number,
                detail=_payment_summary(payment),
            )
            for source_id, payment in payments.items()
        ],
    )

    def transaction(row: dict[str, Any]) -> VendorStatementTransaction:
        payment = payments.get(row["source_id"])
        expense = payment.expense if payment else expenses.get(row["source_id"])
        return VendorStatementTransaction(
            **row,
            expense_id=expense.id if expense else None,
            expense_reference=expense.expense_reference if expense else None,
        )

    position = open_position(
        _expenses_as_of(db, on_statement, end),
        as_of=end,
        closing_balance=totals["balance_due"],
    )
    vendor_references = _vendor_references(db, position.outstanding)
    return VendorStatement(
        statement_number=statement_number(
            "VST",
            vendor.vendor_code,
            end,
            None if currency == vendor.currency else currency,
        ),
        currency=currency,
        vendor=VendorResponse.model_validate(vendor),
        period_start=start,
        period_end=end,
        summary=VendorStatementSummary(**totals),
        transactions=[transaction(row) for row in rows],
        outstanding_expenses=[
            OutstandingExpense(
                expense_id=uuid.UUID(item.source_id),
                expense_reference=item.reference,
                vendor_reference=vendor_references.get(item.source_id),
                expense_date=item.issued,
                due_date=item.due_date,
                total=item.total,
                paid=item.paid,
                balance=item.balance,
                days_overdue=item.days_overdue(end),
            )
            for item in position.outstanding
        ],
        outstanding_total=position.outstanding_total,
        vendor_credit=position.credit,
        ageing=StatementAgeing.model_validate(position.ageing),
        overdue_amount=position.overdue,
        reconciled=position.reconciled,
        reconciliation_difference=position.difference,
        generated_at=datetime.now(UTC),
    )


def _on_statement(vendor: Vendor, currency: str) -> tuple[Any, ...]:
    """The expenses a statement counts, and so the payments on them."""
    return (
        Expense.vendor_id == vendor.id,
        Expense.is_posted,
        Expense.currency == currency,
    )


def _bill_summary(expense: Expense) -> str | None:
    """What the bill was for, with the vendor's own invoice number."""
    parts = (expense.description, expense.vendor_reference)
    return " · ".join(part for part in parts if part) or None


def _payment_summary(payment: ExpensePayment) -> str:
    """How it was paid: ``M-Pesa · QK7XYZ``."""
    parts = (PaymentMethod(payment.payment_method).label, payment.reference)
    return " · ".join(part for part in parts if part)


def _expenses_as_of(
    db: Session, on_statement: tuple[Any, ...], as_of: date
) -> list[OpenItem]:
    """Expenses with a balance, owed or in credit, on ``as_of``."""
    _, balance = Expense.as_of_columns(as_of)
    rows = db.query(
        Expense.id,
        Expense.expense_reference,
        Expense.expense_date,
        Expense.due_date,
        Expense.total_due,
        balance.label("balance"),
    ).filter(*on_statement, Expense.expense_date <= as_of, balance != 0)
    return [
        OpenItem(
            source_id=str(row.id),
            reference=row.expense_reference,
            issued=row.expense_date,
            due_date=row.due_date,
            total=row.total_due,
            paid=row.total_due - row.balance,
        )
        for row in rows
    ]


def _vendor_references(db: Session, items: list[OpenItem]) -> dict[str, str]:
    """The vendor's own invoice numbers of the unpaid bills."""
    if not items:
        return {}
    rows = db.query(Expense.id, Expense.vendor_reference).filter(
        Expense.id.in_([uuid.UUID(item.source_id) for item in items]),
        Expense.vendor_reference.is_not(None),
    )
    return {str(row.id): row.vendor_reference for row in rows}


def _first_activity(
    db: Session, vendor: Vendor, on_statement: tuple[Any, ...], end: date
) -> date:
    """First day with an entry, or the day the vendor was added."""
    days = (
        db.query(func.min(Expense.expense_date)).filter(*on_statement).scalar(),
        db.query(func.min(ExpensePayment.payment_date))
        .join(ExpensePayment.expense)
        .filter(*on_statement, ExpensePayment.counts)
        .scalar(),
    )
    first = min(
        (day for day in days if day is not None),
        default=reporting_date(vendor.created_at),
    )
    return min(first, end)


def _balance_before(db: Session, on_statement: tuple[Any, ...], day: date) -> Decimal:
    """Billed less paid on the statement's expenses, before ``day``."""
    billed = (
        db.query(func.sum(Expense.total_due))
        .filter(*on_statement, Expense.expense_date < day)
        .scalar()
    )
    paid = (
        db.query(func.sum(ExpensePayment.amount))
        .join(ExpensePayment.expense)
        .filter(*on_statement, ExpensePayment.counts, ExpensePayment.payment_date < day)
        .scalar()
    )
    return Decimal(str(billed or "0.00")) - Decimal(str(paid or "0.00"))


def render_pdf(db: Session, statement: VendorStatement) -> bytes:
    """The statement's PDF; a failure surfaces as a 500 the UI can explain."""
    from app.common.pdf_renderer import DocumentPdfRenderer

    try:
        return DocumentPdfRenderer(db).render_vendor_statement(statement)
    except Exception as exc:
        logger.exception(
            "Failed to render vendor statement PDF",
            extra={"vendor_id": str(statement.vendor.id)},
        )
        raise AppException(
            status_code=500,
            detail="PDF could not be generated. Please try again.",
            error_code="PDF_GENERATION_FAILED",
        ) from exc
