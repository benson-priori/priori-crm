"""What invoices and quotes do the same way: pricing, editing and issuing."""

import uuid
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, ClassVar

from app.common.audit import record_audit_event
from app.common.document_service import BaseDocumentService, document_settings
from app.common.exceptions import BadRequestException
from app.common.financial import (
    DocumentTotals,
    apply_document_totals,
    build_line_items,
    validate_document_vat_rate_for_date,
    validate_line_item_treatments_for_date,
)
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


class SalesDocumentService(BaseDocumentService):
    """Base of InvoiceService and QuoteService."""

    #: The line-item model, and its column pointing back at the document.
    _line_model: ClassVar[Any]
    _line_parent: ClassVar[str]

    # Customer and currency

    def _document_currency(
        self, customer: Customer, requested: str | None, *, deal_id: Any = None
    ) -> str:
        """The currency to bill in: the customer's own (handoff §3).

        Only a Sales Desk quote may use the customer's other billing profile.
        Asking for anything else is refused rather than silently changed.
        """
        if requested is None or requested == customer.currency:
            return customer.currency
        if deal_id is not None and requested in {
            profile.currency for profile in customer.billing_profiles
        }:
            return requested
        raise BadRequestException(
            detail=(
                f"{self._document_noun.capitalize()} currency '{requested}' does "
                f"not match the customer's currency '{customer.currency}'. A "
                "customer can only transact in a single currency."
            ),
            field="currency",
        )

    def _terms_due_date(self, customer_id: uuid.UUID, start: date) -> date:
        """When an invoice dated ``start`` falls due on the customer's terms."""
        customer = self._db.get(Customer, customer_id)
        days = customer.payment_terms_days if customer else None
        if days is None:
            days = document_settings(self._db).invoice_due_days
        return start + timedelta(days=days)

    # Lines and totals

    def _price_lines(
        self, raw_lines: list[Any], tax_point: date, pricing: dict[str, Any]
    ) -> tuple[list[dict], DocumentTotals]:
        """Build line rows from a request, with the document's totals."""
        validate_document_vat_rate_for_date(pricing["vat_rate"], tax_point)
        lines = build_line_items(raw_lines, tax_point_date=tax_point)
        # The shared builder knows nothing of products: record which
        # catalogue product each line was priced from (checked to exist here).
        attach_product_ids(self._db, lines, raw_lines)
        return lines, apply_document_totals(lines, **pricing)

    def _add_lines(self, document: Any, lines: Iterable[dict]) -> None:
        for line in lines:
            columns = {k: v for k, v in line.items() if hasattr(self._line_model, k)}
            self._db.add(
                self._line_model(**{self._line_parent: document.id}, **columns)
            )
        self._db.flush()
        # The collection may have been loaded before the rows changed.
        self._db.expire(document, ["line_items"])

    def _set_totals(self, document: Any, totals: DocumentTotals) -> None:
        document.subtotal = totals.subtotal
        document.tax_total = totals.tax_total
        document.total_due = totals.total_due

    def _reprice(self, document: Any) -> None:
        """Work the totals out again from the lines already stored."""
        lines = list(document.line_items)
        if not lines:
            return
        values = [
            {
                "line_total": Decimal(str(line.line_total)),
                "tax_type": line.tax_type,
                "tax_amount": Decimal(str(line.tax_amount)),
            }
            for line in lines
        ]
        totals = apply_document_totals(
            values, **{name: getattr(document, name) for name in PRICING_FIELDS}
        )
        for line, value in zip(lines, values, strict=True):
            line.tax_type = value["tax_type"]
            line.tax_amount = value["tax_amount"]
            if hasattr(self._line_model, "taxable_value"):
                line.taxable_value = value["taxable_value"]
        self._set_totals(document, totals)

    # Creating

    def _new_document(
        self, data: Any, user_id: uuid.UUID | None, deal_id: Any = None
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
            customer, data.currency if "currency" in sent else None, deal_id=deal_id
        )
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
        """Check a new customer and keep the currency in step with them.

        A currency the document already has is left alone, so older documents
        in another currency can still be edited.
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
        else:
            (customer,) = billing.lock_customers(self._db, customer_id)
        changes["currency"] = self._document_currency(
            customer, requested, deal_id=deal_id
        )

    def _apply_edit(self, document: Any, changes: dict[str, Any]) -> None:
        """Apply an edit to a row-locked document.

        Totals are worked out again only when the edit sends lines or changes
        a discount or VAT field: correcting the notes of an issued document
        never alters its figures. Edits to an issued document are audited.
        """
        for name in REQUIRED_FIELDS:
            if name in changes and changes[name] is None:
                del changes[name]
        self._pair_discount(changes)
        self._resolve_customer_change(document, changes)

        def after(name: str) -> Any:
            return changes.get(name, getattr(document, name))

        transaction_date = after("transaction_date")
        if after("due_date") < transaction_date:
            raise BadRequestException(
                detail="due_date must be on or after transaction_date",
                field="due_date",
            )
        pricing = {name: after(name) for name in PRICING_FIELDS}
        if pricing["vat_enabled"] and pricing["vat_rate"] is None:
            raise BadRequestException(
                detail="vat_rate is required when vat_enabled is true",
                field="vat_rate",
            )
        reprice = any(pricing[name] != getattr(document, name) for name in pricing)
        if reprice or "transaction_date" in changes:
            validate_document_vat_rate_for_date(pricing["vat_rate"], transaction_date)

        raw_lines = changes.pop("line_items", None)
        issued = document.stored_status != self._send_draft_status
        before = self._audit_image(document) if issued else {}

        if raw_lines is not None:
            lines, totals = self._price_lines(raw_lines, transaction_date, pricing)
            self._db.query(self._line_model).filter(
                getattr(self._line_model, self._line_parent) == document.id
            ).delete()
            self._add_lines(document, lines)
        elif "transaction_date" in changes:
            validate_line_item_treatments_for_date(
                document.line_items, transaction_date
            )

        for name, value in changes.items():
            setattr(document, name, value)
        if raw_lines is not None:
            self._set_totals(document, totals)
        elif reprice:
            self._reprice(document)

        document.version += 1
        self._db.flush()
        if "customer_id" in changes:
            self._db.expire(document, ["customer"])

        if issued:
            self._record_edit(document, before)

    @staticmethod
    def _audit_image(document: Any) -> dict[str, Any]:
        """The figures and parties of a document, as stored in the audit trail."""

        def text(value: Any) -> str | None:
            return None if value is None else str(value)

        image: dict[str, Any] = {
            name: text(getattr(document, name)) for name in AUDITED_FIELDS
        }
        image["lines"] = [
            [line.item_name, text(line.quantity), text(line.unit_price), line.tax_type]
            for line in document.line_items
        ]
        return image

    def _record_edit(self, document: Any, before: dict[str, Any]) -> None:
        """Audit what an edit changed on an issued document."""
        after = self._audit_image(document)
        changed = [name for name in before if before[name] != after[name]]
        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type=self._document_noun,
            entity_id=document.id,
            action="edited_after_issue",
            before={name: before[name] for name in changed},
            after={name: after[name] for name in changed},
        )

    # Issuing

    def _issue(self, document: Any, sent_at: Any) -> None:
        """Draft to sent: the one path behind "Mark as sent" and "Send".

        A draft priced under older rounding rules is brought up to date here;
        from now on its figures only change if someone edits it.
        """
        if document.stored_status == self._send_draft_status:
            self._reprice(document)
        super()._issue(document, sent_at)
