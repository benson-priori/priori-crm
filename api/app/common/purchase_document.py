"""What expenses and purchase orders do the same way: vendor and pricing."""

from datetime import date
from decimal import Decimal
from typing import Any

from app.common.currencies import require_enabled
from app.common.exceptions import BadRequestException
from app.common.financial import DocumentTotals, apply_document_totals
from app.common.priced_document import PricedDocumentService
from app.common.reporting_time import reporting_date
from app.constants.enums import DiscountType
from app.modules.vendors import billing
from app.modules.vendors.models import Vendor


class PurchaseDocumentService(PricedDocumentService):
    """Base of ExpenseService and PurchaseOrderService."""

    _party_field = "vendor_id"
    #: Purchases are discounted by percentage only (handoff §3).
    _pricing_fields = ("discount_percentage", "vat_enabled", "vat_rate")

    @property
    def _noun(self) -> str:
        """What to call the document in a message."""
        return self._document_noun.replace("_", " ")

    # Vendor and currency

    def _document_currency(self, vendor: Vendor, requested: str | None) -> str:
        """The currency to buy in: the vendor's own (handoff §3).

        Asking for anything else is refused rather than silently changed.
        """
        if requested is None or requested == vendor.currency:
            return str(vendor.currency)
        raise BadRequestException(
            detail=(
                f"{self._noun.capitalize()} currency '{requested}' does "
                f"not match the vendor's currency '{vendor.currency}'. A vendor "
                "can only transact in a single currency."
            ),
            field="currency",
        )

    def _prepare_edit(self, document: Any, changes: dict[str, Any]) -> None:
        """Check a new vendor and keep the currency in step with them."""
        if changes.get("vat_enabled") is False:
            changes["vat_rate"] = None
        if changes.get("vendor_id", document.vendor_id) == document.vendor_id:
            changes.pop("vendor_id", None)
            return
        vendor = billing.lock_billable_vendor(
            self._db, changes["vendor_id"], self._noun
        )
        if vendor.currency != document.currency:
            require_enabled(self._db, vendor.currency)
            changes["currency"] = vendor.currency

    # Totals

    @staticmethod
    def _work_out_totals(lines: list[dict], pricing: dict[str, Any]) -> DocumentTotals:
        percentage = pricing["discount_percentage"]
        return apply_document_totals(
            lines,
            discount_type=DiscountType.PERCENTAGE if percentage else None,
            discount_amount=None,
            **pricing,
        )

    def _require_positive_total(self, total: Decimal) -> None:
        if total <= 0:
            raise BadRequestException(
                detail=f"The {self._noun} total must be more than zero.",
                field="line_items",
            )

    def _set_totals(self, document: Any, totals: DocumentTotals) -> None:
        self._require_positive_total(totals.total_due)
        super()._set_totals(document, totals)

    @staticmethod
    def _copied_lines(original: Any) -> list[dict[str, Any]]:
        """A document's lines as input for another one."""
        return [
            {
                "item_name": item.item_name,
                "description": item.description,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "tax_type": item.tax_type,
            }
            for item in original.line_items
        ]


def require_day_between(
    day: date, earliest: date, *, what: str, start: str, field: str
) -> None:
    """``day`` must fall between ``earliest`` (the ``start`` date) and today."""
    if day < earliest:
        raise BadRequestException(
            detail=(
                f"The {what} date cannot be before the {start} date "
                f"({earliest.strftime('%d %B %Y')})."
            ),
            field=field,
        )
    require_not_future(day, what=what, field=field)


def require_not_future(day: date, *, what: str, field: str) -> None:
    if day > reporting_date():
        raise BadRequestException(
            detail=f"The {what} date cannot be in the future.", field=field
        )
