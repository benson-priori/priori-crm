"""What every priced document does the same way: pricing and editing.

Invoices, quotes, expenses and purchase orders all have lines, a discount,
VAT and totals. The arithmetic is ``apply_document_totals``; this is the one
path that applies it to a stored document, so the four cannot drift apart.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any, ClassVar

from app.common.audit import record_audit_event
from app.common.database import assert_version
from app.common.document_service import BaseDocumentService
from app.common.exceptions import BadRequestException
from app.common.exchange_rate import checked_exchange_rate
from app.common.financial import (
    DocumentTotals,
    apply_document_totals,
    build_line_items,
    validate_document_vat_rate_for_date,
    validate_line_item_treatments_for_date,
)


def items_summary(document: Any) -> str:
    """What a document is for: ``IT support retainer and 2 more items``."""
    if not document.line_items:
        return ""
    first, more = document.line_items[0].item_name, len(document.line_items) - 1
    if not more:
        return str(first)
    return f"{first} and {more} more item{'' if more == 1 else 's'}"


class PricedDocumentService(BaseDocumentService):
    """Base of SalesDocumentService and PurchaseDocumentService."""

    #: The line-item model, and its column pointing back at the document.
    _line_model: ClassVar[Any]
    _line_parent: ClassVar[str]

    # What this kind of document calls its party, dates and total.
    _party_field: ClassVar[str]
    _date_field: ClassVar[str]
    _due_field: ClassVar[str]
    _total_field: ClassVar[str] = "total_due"

    #: The document fields, besides its lines, that decide its totals.
    _pricing_fields: ClassVar[tuple[str, ...]]
    #: Fields a document cannot be without: null in an update is "unchanged".
    _required_fields: ClassVar[tuple[str, ...]]
    #: What the audit trail records when an issued document is edited.
    _audited_fields: ClassVar[tuple[str, ...]]

    # Lines and totals

    def _price_lines(
        self, raw_lines: list[Any], tax_point: date, pricing: dict[str, Any]
    ) -> tuple[list[dict], DocumentTotals]:
        """Build line rows from a request, with the document's totals."""
        validate_document_vat_rate_for_date(pricing["vat_rate"], tax_point)
        lines = build_line_items(raw_lines, tax_point_date=tax_point)
        return lines, self._work_out_totals(lines, pricing)

    @staticmethod
    def _work_out_totals(lines: list[dict], pricing: dict[str, Any]) -> DocumentTotals:
        """The document's totals, setting each line's tax on the way."""
        return apply_document_totals(lines, **pricing)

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
        setattr(document, self._total_field, totals.total_due)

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
        totals = self._work_out_totals(
            values, {name: getattr(document, name) for name in self._pricing_fields}
        )
        for line, value in zip(lines, values, strict=True):
            line.tax_type = value["tax_type"]
            line.tax_amount = value["tax_amount"]
            if hasattr(self._line_model, "taxable_value"):
                line.taxable_value = value["taxable_value"]
        self._set_totals(document, totals)

    # Editing

    def _prepare_edit(self, document: Any, changes: dict[str, Any]) -> None:
        """Adjust or refuse ``changes`` before they are applied (override)."""

    def _is_issued(self, document: Any) -> bool:
        """Whether edits to this document are audited."""
        return bool(document.stored_status != self._send_draft_status)

    def _apply_edit(self, document: Any, changes: dict[str, Any]) -> None:
        """Apply an edit to a row-locked document.

        Totals are worked out again only when the edit sends lines or changes
        a discount or VAT field: correcting the notes of an issued document
        never alters its figures. Edits to an issued document are audited.
        """
        for name in self._required_fields:
            if name in changes and changes[name] is None:
                del changes[name]
        self._prepare_edit(document, changes)

        def after(name: str) -> Any:
            return changes.get(name, getattr(document, name))

        tax_point = after(self._date_field)
        due = after(self._due_field)
        if due is not None and due < tax_point:
            raise BadRequestException(
                detail=f"{self._due_field} must be on or after {self._date_field}",
                field=self._due_field,
            )
        pricing = {name: after(name) for name in self._pricing_fields}
        if pricing["vat_enabled"] and pricing["vat_rate"] is None:
            raise BadRequestException(
                detail="vat_rate is required when vat_enabled is true",
                field="vat_rate",
            )
        reprice = any(pricing[name] != getattr(document, name) for name in pricing)
        if reprice or self._date_field in changes:
            validate_document_vat_rate_for_date(pricing["vat_rate"], tax_point)

        raw_lines = changes.pop("line_items", None)
        issued = self._is_issued(document)
        before = self._audit_image(document) if issued else {}
        if changes.get("currency", document.currency) != document.currency and hasattr(
            document, "exchange_rate"
        ):
            # The rate was for the currency the document is leaving.
            document.exchange_rate = None

        if raw_lines is not None:
            lines, totals = self._price_lines(raw_lines, tax_point, pricing)
            self._db.query(self._line_model).filter(
                getattr(self._line_model, self._line_parent) == document.id
            ).delete()
            self._add_lines(document, lines)
        elif self._date_field in changes:
            validate_line_item_treatments_for_date(document.line_items, tax_point)

        for name, value in changes.items():
            setattr(document, name, value)
        if raw_lines is not None:
            self._set_totals(document, totals)
        elif reprice:
            self._reprice(document)

        document.version += 1
        self._db.flush()
        if self._party_field in changes:
            self._db.expire(document, [self._party_field.removesuffix("_id")])

        if issued:
            self._record_edit(document, before)

    def set_exchange_rate(
        self, document_id: Any, rate: Decimal | None, expected_version: int
    ) -> Any:
        """Set or clear the rate that converts a document for the VAT report.

        Allowed whatever is paid, because it changes no amount on the document.
        A cancelled one is in no report, so it is left alone. Audited.
        """
        self.require_privileged_actor("set exchange rates")
        assert_version(self._db, self._send_model, document_id, expected_version)
        document = self._get_locked(document_id)
        if document.stored_status == "canceled":
            raise BadRequestException(
                detail=f"This {self._document_noun} is cancelled.", field="status"
            )
        before = document.exchange_rate
        document.exchange_rate = checked_exchange_rate(document.currency, rate)
        if document.exchange_rate != before:
            document.version += 1
            self._db.flush()
            record_audit_event(
                self._db,
                actor_id=self._actor_id,
                entity_type=self._document_noun,
                entity_id=document.id,
                action="exchange_rate_set",
                before={"exchange_rate": None if before is None else str(before)},
                after={"exchange_rate": None if rate is None else str(rate)},
            )
        return document

    def _audit_image(self, document: Any) -> dict[str, Any]:
        """The figures and parties of a document, as stored in the audit trail."""

        def text(value: Any) -> str | None:
            return None if value is None else str(value)

        image: dict[str, Any] = {
            name: text(getattr(document, name)) for name in self._audited_fields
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
