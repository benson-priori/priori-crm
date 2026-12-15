"""Display/conversion FX conventions (Sales Desk, issue #44).

Single source of truth for currency conversion across the Quotes & pricing
surfaces: the USD-equivalent column on the quote list, the conversions row
in the quote builder, and any other display-only conversion.

Conventions (calibrated against the verbatim design exports on branch
``sales-desk-designs``):

- Rates are shillings per unit: the dollar's in the organisation's Money and
  tax settings, every other currency's in its Currencies settings. Here they
  are read as *units of currency per 1 USD*, the dollar being the pivot.
- The VAT report converts foreign documents to shillings at their own
  exchange rate, or at this one, and then says so (:func:`tax_currency_rate`).
- Conversions are DISPLAY-ONLY. Nothing converted here is ever persisted as
  a document amount; quotes are stored solely in their own currency
  and totals are computed by the existing document services.
- All results are quantized with the shared money policy
  (:func:`app.common.financial.quantize_money`).
"""

from decimal import Decimal

from app.common.financial import quantize_money
from app.constants.enums import TAX_CURRENCY


def units_per_usd(currency: str) -> Decimal:
    """Units of ``currency`` per 1 USD, from the organisation's settings.

    Raises ``ValueError`` for a currency the organisation never set up. One
    that a record uses cannot be removed from the settings, only turned off.
    """
    from app.modules.settings import cache

    return cache.current().units_per_usd(currency)


def tax_currency_rate(currency: str) -> Decimal:
    """Shillings for one unit of ``currency``, from the organisation's settings.

    The VAT report's estimate for a document without its own exchange rate.
    """
    from app.modules.settings import cache

    return cache.current().kes_rate(currency).quantize(Decimal("0.000001"))


def foreign_tax_rates() -> dict[str, Decimal]:
    """:func:`tax_currency_rate` of every currency set up, except the shilling."""
    from app.modules.settings import cache

    return {
        code: tax_currency_rate(code)
        for code in cache.current().currencies.codes
        if code != TAX_CURRENCY
    }


def usd_equivalent(amount: Decimal, currency: str) -> Decimal:
    """Convert an amount in ``currency`` to its USD equivalent (2 dp)."""
    return quantize_money(Decimal(amount) / units_per_usd(currency))


def convert_from_usd(amount_usd: Decimal, currency: str) -> Decimal:
    """Convert a USD amount into ``currency`` (2 dp)."""
    return quantize_money(Decimal(amount_usd) * units_per_usd(currency))


def reference_conversions(amount: Decimal, currency: str) -> dict[str, Decimal]:
    """The builder's conversions row for an amount in ``currency``.

    The amount in both currencies: its own, unchanged, and the other one
    converted through the organisation's rate (design: "~= $1,489.44").
    """
    usd = usd_equivalent(amount, currency)
    return {
        "USD": usd,
        "KES": quantize_money(Decimal(amount))
        if str(currency) == "KES"
        else convert_from_usd(usd, "KES"),
    }
