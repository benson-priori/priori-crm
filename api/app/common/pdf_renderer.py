"""The PDF of a record: its content under the right letterhead.

An issued document keeps the letterhead, colours, date style and payment
details it was issued with (its owner snapshot), so a later change in Settings
never alters it. Everything else prints the organisation as it is now.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session


class DocumentPdfRenderer:
    """Render any document with the organisation's branding."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def load_owner_branding(self, entity: Any) -> tuple[Any, Any]:
        """The letterhead and logo of a document: frozen once issued."""
        return self._letterhead(self._snapshot(entity))

    def load_live_branding(self) -> tuple[Any, Any]:
        """The letterhead and logo as they are in Settings now."""
        return self._letterhead(None)

    def _snapshot(self, entity: Any) -> Any:
        from app.modules.owner.models import OwnerProfileSnapshot

        if entity.owner_snapshot_id is None:
            return None
        return self._db.get(OwnerProfileSnapshot, entity.owner_snapshot_id)

    def _letterhead(self, snapshot: Any) -> tuple[Any, Any]:
        from app.modules.owner.service import OwnerService

        service = OwnerService(self._db)
        source = service.current_profile() if snapshot is None else snapshot
        return service.owner_info(source), service.load_logo_bytes(source)

    def _render_issued(self, method: str, entity: Any) -> bytes:
        """``entity`` drawn by a ``DocumentPDFGenerator`` method."""
        from app.common.document_format import DocumentFormat, use_document_format
        from app.common.pdf import DocumentPDFGenerator

        snapshot = self._snapshot(entity)
        owner, logo_bytes = self._letterhead(snapshot)
        look = None if snapshot is None else DocumentFormat.from_snapshot(snapshot)
        with use_document_format(look):
            return getattr(DocumentPDFGenerator(), method)(
                entity, owner=owner, logo_bytes=logo_bytes
            )

    def render_invoice(self, invoice: Any) -> bytes:
        return self._render_issued("generate_invoice_pdf", invoice)

    def render_quote(self, quote: Any) -> bytes:
        return self._render_issued("generate_quote_pdf", quote)

    def render_purchase_order(self, purchase_order: Any) -> bytes:
        return self._render_issued("generate_purchase_order_pdf", purchase_order)

    def render_expense(self, expense: Any) -> bytes:
        """An internal record, so it has no frozen letterhead."""
        from app.common.pdf import DocumentPDFGenerator

        owner, logo_bytes = self.load_live_branding()
        return DocumentPDFGenerator().generate_expense_pdf(expense, owner, logo_bytes)

    def render_sales_quote(self, quote: Any) -> bytes:
        from app.common.pdf import DocumentPDFGenerator

        owner, logo_bytes = self.load_live_branding()
        return DocumentPDFGenerator().generate_sales_quote_pdf(quote, owner, logo_bytes)

    def render_customer_statement(self, statement: Any) -> bytes:
        """Statements are made for a period on request, so they print the
        letterhead of today."""
        from app.common.statement_pdf import customer_statement_pdf

        owner, logo_bytes = self.load_live_branding()
        return customer_statement_pdf(statement, owner=owner, logo_bytes=logo_bytes)

    def render_vendor_statement(self, statement: Any) -> bytes:
        from app.common.statement_pdf import vendor_statement_pdf

        owner, logo_bytes = self.load_live_branding()
        return vendor_statement_pdf(statement, owner=owner, logo_bytes=logo_bytes)
