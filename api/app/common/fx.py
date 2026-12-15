"""Display/conversion FX conventions (Sales Desk, issue #44).

Single source of truth for currency conversion across the Quotes & pricing
surfaces: the USD-equivalent column on the quote list, the conversions row
in the quote builder, and any other display-only conversion.

Conventions (calibrated against the verbatim design exports on branch
``sales-desk-designs``):

- Rates are expressed as *units of currency per 1 USD* and come from the
  organisation's Money and tax settings; an organisation that never set
  them gets :data:`app.constants.settings_defaults.DEFAULT_FX_UNITS_PER_USD`.
- The VAT report converts foreign documents to shillings at their own
  exchange rate, or at this one, and then says so (:func:`tax_currency_rate`).
- Conversions are DISPLAY-ONLY. Nothing converted here is ever persisted as
  a document amount; quotes are stored solely in their own (USD/KES)
  currency and totals are computed by the existing document services.
- All results are quantized with the shared money policy
  (:func:`app.common.financial.quantize_money`).
"""

from decimal import Decimal

from app.common.financial import quantize_money
from app.constants.enums import TAX_CURRENCY


def units_per_usd(currency: str) -> Decimal:
    """Units of ``currency`` per 1 USD, from the organisation's settings.

    Raises ``ValueError`` for a currency outside the FX table — a missing
    rate is a display-correctness bug, and the Currency enum already
    constrains callers to valid values.
    """
    from app.modules.settings import cache

    return cache.current().money.units_per_usd(currency)


def tax_currency_rate(currency: str) -> Decimal:
    """Shillings for one unit of ``currency``, from the organisation's settings.

    The VAT report's estimate for a document without its own exchange rate.
    """
    rate = units_per_usd(TAX_CURRENCY) / units_per_usd(currency)
    return rate.quantize(Decimal("0.000001"))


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
