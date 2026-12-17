"""Which currencies an organisation may use, and the checks that hold it to them.

An admin keeps the list in Settings > Currencies. A currency that is turned off
takes on nothing new (no customer, vendor, deal or document), while what
already uses it can still be edited, issued, paid and reported.
"""

from typing import Annotated

from pydantic import AfterValidator, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.exceptions import BadRequestException, ValidationException
from app.constants.currencies import CURRENCY_CODES


def _known_code(code: str) -> str:
    if code not in CURRENCY_CODES:
        raise ValueError("Use a supported ISO 4217 currency code, such as EUR")
    return code


#: A currency in a request or a response. That the organisation uses it is
#: checked where it is taken on (:func:`require_enabled`).
CurrencyCode = Annotated[str, Field(pattern="^[A-Z]{3}$"), AfterValidator(_known_code)]


def currency_check(column: str = "currency") -> str:
    """The SQL of a currency column's CHECK constraint."""
    return f"length({column}) = 3 AND {column} = upper({column})"


def require_enabled(db: Session, code: str, field: str = "currency") -> None:
    """Refuse something new in a currency the organisation does not use."""
    from app.modules.settings import cache

    enabled = cache.load(db).currencies.enabled_codes
    if code not in enabled:
        raise BadRequestException(
            detail=(
                f"{code} is not turned on for your organisation. Use one of "
                f"{', '.join(enabled)}, or ask an admin to turn it on in "
                "Settings > Currencies."
            ),
            field=field,
        )


def currencies_in_use(db: Session, codes: set[str]) -> list[str]:
    """Which of ``codes`` some record of the organisation is in."""
    from app.modules.companies.models import Company
    from app.modules.customers.models import Customer, CustomerBillingProfile
    from app.modules.deals.models import Deal
    from app.modules.expenses.models import Expense
    from app.modules.invoices.models import Invoice
    from app.modules.products.models import ProductPrice
    from app.modules.purchase_orders.models import PurchaseOrder
    from app.modules.quotes.models import Quote
    from app.modules.vendors.models import Vendor

    if not codes:
        return []
    columns = (
        Customer.currency,
        Customer.primary_currency,
        CustomerBillingProfile.currency,
        Vendor.currency,
        Company.currency,
        Deal.currency,
        ProductPrice.currency,
        Quote.currency,
        Invoice.currency,
        PurchaseOrder.currency,
        Expense.currency,
    )
    used: set[str] = set()
    for column in columns:
        used.update(db.scalars(select(column).where(column.in_(codes)).distinct()))
    return sorted(used)


def require_configured(code: str) -> str:
    """A currency to report in: one set up here, even if it is now off."""
    from app.modules.settings import cache

    configured = cache.current().currencies.codes
    if code not in configured:
        message = (
            f"{code} is not one of your organisation's currencies: "
            f"{', '.join(configured)}."
        )
        raise ValidationException(
            detail=message,
            errors=[
                {"field": "currency", "reason": "not_configured", "message": message}
            ],
        )
    return code
