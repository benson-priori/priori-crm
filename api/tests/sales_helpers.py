"""Builders for the sales tests: real customers, invoices and quotes."""

from datetime import date, timedelta
from decimal import Decimal
from itertools import count

from app.common.reporting_time import reporting_date
from app.constants.enums import PaymentMethod, TaxType
from app.modules.customers.models import Customer
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import CustomerService
from app.modules.invoices.models import Invoice, Payment
from app.modules.invoices.schemas import InvoiceCreate, PaymentCreate
from app.modules.invoices.service import InvoiceService
from app.modules.quotes.models import Quote
from app.modules.quotes.schemas import QuoteCreate
from app.modules.quotes.service import QuoteService

_names = count(1)


def day(offset: int) -> date:
    """The reporting date moved by ``offset`` days."""
    return reporting_date() + timedelta(days=offset)


def line(price="100.00", quantity="1", tax_type=TaxType.NO_TAX) -> dict:
    return {
        "item_name": "Service",
        "description": "Consulting",
        "quantity": Decimal(quantity),
        "unit_price": Decimal(price),
        "tax_type": tax_type,
    }


def make_customer(db, name: str | None = None, **values) -> Customer:
    data = {
        "customer_type": "business",
        "company_name": name or f"Sales Customer {next(_names)}",
        "country": "KE",
        **values,
    }
    return CustomerService(db).create(CustomerCreate(**data))


def make_invoice(
    db,
    customer: Customer,
    *,
    sent: bool = False,
    dated: int = 0,
    due: int = 30,
    lines: list[dict] | None = None,
    **values,
) -> Invoice:
    """An invoice dated and due ``dated``/``due`` days from today."""
    service = InvoiceService(db)
    invoice = service.create(
        InvoiceCreate(
            customer_id=customer.id,
            transaction_date=day(dated),
            due_date=day(due),
            line_items=lines or [line()],
            **values,
        )
    )
    return service.mark_as_sent(invoice.id) if sent else invoice


def make_quote(
    db,
    customer: Customer,
    *,
    dated: int = 0,
    valid: int = 30,
    lines: list[dict] | None = None,
    deal_id=None,
    **values,
) -> Quote:
    return QuoteService(db).create(
        QuoteCreate(
            customer_id=customer.id,
            transaction_date=day(dated),
            due_date=day(valid),
            line_items=lines or [line()],
            **values,
        ),
        deal_id=deal_id,
    )


def pay(db, invoice: Invoice, amount: str, dated: int = 0, **values) -> Payment:
    data = {
        "amount": Decimal(amount),
        "payment_date": day(dated),
        "payment_method": PaymentMethod.BANK_TRANSFER,
        "reference": "TRX-1",
        **values,
    }
    return InvoiceService(db).record_payment(invoice.id, PaymentCreate(**data))
