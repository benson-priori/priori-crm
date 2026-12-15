"""Shared PDF orchestration for branded documents.

Invoices, quotes and purchase orders carried near-identical
``_render_pdf``/``generate_pdf`` implementations: resolve the owner header
(the document's immutable snapshot when issued, else the live profile), read
the logo bytes, then call the matching ``DocumentPDFGenerator`` method.
``DocumentPdfRenderer`` owns that orchestration in one place; the services
delegate to it.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session


class DocumentPdfRenderer:
    """Render invoice/quote/PO PDFs with shared owner-branding resolution."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def load_owner_branding(self, entity: Any) -> tuple[Any, Any]:
        """Resolve the owner header (info + logo bytes) for a document PDF.

        Uses the document's immutable owner snapshot when issued, else the
        live profile, so editing the live profile can never re-brand an
        already-issued document.
        """
        from app.modules.owner.models import OwnerProfileSnapshot
        from app.modules.owner.service import OwnerService

        owner_service = OwnerService(self._db)
        if entity.owner_snapshot_id is not None:
            source = self._db.get(OwnerProfileSnapshot, entity.owner_snapshot_id)
        else:
            source = owner_service.current_profile()
        return (
            owner_service.owner_info(source),
            owner_service.load_logo_bytes(source),
        )

    def render_invoice(self, invoice: Any) -> bytes:
        """Render a PDF for an already-loaded invoice."""
        from app.common.pdf import DocumentPDFGenerator

        owner_info, logo_bytes = self.load_owner_branding(invoice)
        return DocumentPDFGenerator().generate_invoice_pdf(
            invoice, owner=owner_info, logo_bytes=logo_bytes
        )

    def render_quote(self, quote: Any) -> bytes:
        """Render a PDF for an already-loaded quote."""
        from app.common.pdf import DocumentPDFGenerator

        owner_info, logo_bytes = self.load_owner_branding(quote)
        return DocumentPDFGenerator().generate_quote_pdf(
            quote, owner=owner_info, logo_bytes=logo_bytes
        )

    def render_purchase_order(self, purchase_order: Any) -> bytes:
        """Render a PDF for an already-loaded purchase order.

        Branding comes from the order's snapshot once sent, else from the live
        profile, as for invoices and quotes.
        """
        from app.common.pdf import DocumentPDFGenerator

        owner_info, logo_bytes = self.load_owner_branding(purchase_order)
        return DocumentPDFGenerator().generate_purchase_order_pdf(
            purchase_order, owner=owner_info, logo_bytes=logo_bytes
        )

    def load_live_branding(self) -> tuple[Any, Any]:
        """Resolve the owner header (info + logo bytes) from the live profile.

        For documents that carry no immutable owner snapshot (e.g. a
        statement of accounts, which is always generated fresh for a
        period), the header is always the current live profile.
        """
        from app.modules.owner.service import OwnerService

        owner_service = OwnerService(self._db)
        source = owner_service.current_profile()
        return (
            owner_service.owner_info(source),
            owner_service.load_logo_bytes(source),
        )

    def render_customer_statement(self, statement: Any) -> bytes:
        """Render a customer statement-of-accounts PDF.

        Statements have no owner snapshot (they are generated on demand
        for a period), so branding always resolves from the live profile.
        """
        from app.common.statement_pdf import customer_statement_pdf

        owner_info, logo_bytes = self.load_live_branding()
        return customer_statement_pdf(
            statement, owner=owner_info, logo_bytes=logo_bytes
        )

    def render_vendor_statement(self, statement: Any) -> bytes:
        """Render a vendor statement PDF, under the live profile likewise."""
        from app.common.statement_pdf import vendor_statement_pdf

        owner_info, logo_bytes = self.load_live_branding()
        return vendor_statement_pdf(statement, owner=owner_info, logo_bytes=logo_bytes)
