"""What invoices and quotes do the same way: customer, currency and issuing."""

import uuid
from datetime import date, timedelta
from typing import Any

from app.common.currencies import require_enabled
from app.common.document_service import document_settings
from app.common.exceptions import BadRequestException
from app.common.financial import DocumentTotals
from app.common.priced_document import PricedDocumentService
from app.constants.enums import DiscountType
from app.modules.customers import billing
from app.modules.customers.models import Customer
from app.modules.products.catalogue import attach_product_ids

#: The document fields, besides its lines, that decide its totals.
PRICING_FIELDS = (
    "discount_type",
    "discount_amount",
    "discount_percentage",
    "vat_enabled",
    "vat_rate",
)

#: Fields a document cannot be without: null in an update means "unchanged".
REQUIRED_FIELDS = (
    "customer_id",
    "transaction_date",
    "due_date",
    "currency",
    "line_items",
    "vat_enabled",
)

#: What the audit trail records when an issued document is edited.
AUDITED_FIELDS = (
    "customer_id",
    "transaction_date",
    "due_date",
    "currency",
    "subtotal",
    "tax_total",
    "total_due",
    *PRICING_FIELDS,
)


class SalesDocumentService(PricedDocumentService):
    """Base of InvoiceService and QuoteService."""

    _party_field = "customer_id"
    _date_field = "transaction_date"
    _due_field = "due_date"
    _pricing_fields = PRICING_FIELDS
    _required_fields = REQUIRED_FIELDS
    _audited_fields = AUDITED_FIELDS

    # Customer and currency

    @staticmethod
    def _document_currency(customer: Customer, requested: str | None) -> str:
        """The currency to bill in: the customer's own unless one is asked for.

        It must be one they have a billing profile in, which holds the terms
        and tax treatment for it. Anything else is refused, not changed.
        """
        if requested is None or requested == customer.currency:
            return customer.currency
        if customer.profile_in(requested):
            return requested
        known = {profile.currency for profile in customer.billing_profiles}
        usable = billing.own_first(customer, {customer.currency, *known})
        raise BadRequestException(
            detail=(
                f"{customer.display_name} has no billing profile in {requested}. "
                f"Bill them in {' or '.join(usable)}."
            ),
            field="currency",
        )

    def _terms_due_date(
        self, customer_id: uuid.UUID, currency: str, start: date
    ) -> date:
        """When an invoice dated ``start`` falls due on the customer's terms
        for that currency."""
        customer = self._db.get(Customer, customer_id)
        profile = customer.profile_in(currency) if customer else None
        days = (
            profile.payment_terms_days
            if profile
            else document_settings(self._db).invoice_due_days
        )
        return start + timedelta(days=days)

    # Lines

    def _price_lines(
        self, raw_lines: list[Any], tax_point: date, pricing: dict[str, Any]
    ) -> tuple[list[dict], DocumentTotals]:
        lines, totals = super()._price_lines(raw_lines, tax_point, pricing)
        # The shared builder knows nothing of products: record which
        # catalogue product each line was priced from (checked to exist here).
        attach_product_ids(self._db, lines, raw_lines)
        return lines, totals

    # Creating

    def _new_document(
        self, data: Any, user_id: uuid.UUID | None
    ) -> tuple[dict[str, Any], list[dict]]:
        """Column values and line rows of a new draft.

        Locks the customer, so their currency cannot change before the new
        document, which pins it, is saved.
        """
        sent = data.model_fields_set
        customer = billing.lock_billable_customer(
            self._db, data.customer_id, self._document_noun
        )
        currency = self._document_currency(
            customer, data.currency if "currency" in sent else None
        )
        require_enabled(self._db, currency)
        vat_enabled, vat_rate = self._resolve_vat(
            data.vat_enabled,
            data.vat_rate,
            fields_sent={"vat_enabled", "vat_rate"} & sent,
        )
        pricing = {
            "discount_type": data.discount_type,
            "discount_amount": data.discount_amount,
            "discount_percentage": data.discount_percentage,
            "vat_enabled": vat_enabled,
            "vat_rate": vat_rate,
        }
        lines, totals = self._price_lines(
            data.line_items, data.transaction_date, pricing
        )
        # Left out entirely, a new document carries the organisation's terms.
        terms = data.terms_and_conditions
        if "terms_and_conditions" not in sent:
            terms = getattr(document_settings(self._db), f"{self._document_noun}_terms")
        values = {
            "customer_id": data.customer_id,
            "transaction_date": data.transaction_date,
            "due_date": data.due_date,
            "currency": currency,
            "status": self._send_draft_status,
            "subtotal": totals.subtotal,
            "tax_total": totals.tax_total,
            "total_due": totals.total_due,
            "notes": data.notes,
            "terms_and_conditions": terms,
            "created_by": user_id,
            **pricing,
        }
        return values, lines

    @staticmethod
    def _copied_values(original: Any) -> dict[str, Any]:
        """What a duplicate, or an invoice made from a quote, takes over."""
        return {
            "customer_id": original.customer_id,
            "currency": original.currency,
            "line_items": [
                {
                    "item_name": item.item_name,
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "tax_type": item.tax_type,
                    "product_id": item.product_id,
                }
                for item in original.line_items
            ],
            "notes": original.notes,
            "terms_and_conditions": original.terms_and_conditions,
            **{name: getattr(original, name) for name in PRICING_FIELDS},
        }

    # Editing

    def _prepare_edit(self, document: Any, changes: dict[str, Any]) -> None:
        self._pair_discount(changes)
        self._resolve_customer_change(document, changes)

    @staticmethod
    def _pair_discount(changes: dict[str, Any]) -> None:
        """Clear the discount value that does not go with a new type."""
        if "discount_type" not in changes:
            return
        kind = changes["discount_type"]
        if kind != DiscountType.AMOUNT:
            changes.setdefault("discount_amount", None)
        if kind != DiscountType.PERCENTAGE:
            changes.setdefault("discount_percentage", None)

    def _resolve_customer_change(self, document: Any, changes: dict[str, Any]) -> None:
        """Check a new customer, and which currency the document is in with them.

        With the same customer the currency is fixed: its prices were entered
        in it. Only a Sales Desk quote can move to another billing profile.
        """
        deal_id = getattr(document, "deal_id", None)
        customer_id = changes.get("customer_id", document.customer_id)
        requested = changes.get("currency")
        if customer_id != document.customer_id:
            if deal_id is not None:
                raise BadRequestException(
                    detail="A Sales Desk quote stays with its deal's customer.",
                    field="customer_id",
                )
            customer = billing.lock_billable_customer(
                self._db, customer_id, self._document_noun
            )
        elif requested is None or requested == document.currency:
            return
        elif deal_id is None:
            raise BadRequestException(
                detail=(
                    f"This {self._document_noun} is in {document.currency}, which "
                    "cannot be changed. Make a new one to bill in another currency."
                ),
                field="currency",
            )
        else:
            (customer,) = billing.lock_customers(self._db, customer_id)
        currency = self._document_currency(customer, requested)
        if currency != document.currency:
            require_enabled(self._db, currency)
        changes["currency"] = currency

    # Issuing

    def _issue(self, document: Any, sent_at: Any) -> None:
        """Draft to sent: the one path behind "Mark as sent" and "Send".

        A draft priced under older rounding rules is brought up to date here;
        from now on its figures only change if someone edits it.
        """
        if document.stored_status == self._send_draft_status:
            self._reprice(document)
        super()._issue(document, sent_at)
