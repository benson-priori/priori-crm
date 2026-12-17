"""PDF generation for documents: one entry point for each kind.

The layouts are in ``document_pdf.py`` and ``statement_pdf.py``, drawn with
``pdf_layout.py``. ``owner`` is an optional ``OwnerInfo`` (the document's
frozen snapshot once issued, else the live profile) and ``logo_bytes`` the
optional logo.
"""

from typing import Any

from app.common import document_pdf


class DocumentPDFGenerator:
    """Branded PDF documents, as bytes."""

    def generate_invoice_pdf(
        self, invoice: Any, owner: Any = None, logo_bytes: bytes | None = None
    ) -> bytes:
        return document_pdf.invoice_pdf(invoice, owner, logo_bytes)

    def generate_quote_pdf(
        self, quote: Any, owner: Any = None, logo_bytes: bytes | None = None
    ) -> bytes:
        return document_pdf.quote_pdf(quote, owner, logo_bytes)

    def generate_purchase_order_pdf(
        self, purchase_order: Any, owner: Any = None, logo_bytes: bytes | None = None
    ) -> bytes:
        return document_pdf.purchase_order_pdf(purchase_order, owner, logo_bytes)

    def generate_expense_pdf(
        self, expense: Any, owner: Any = None, logo_bytes: bytes | None = None
    ) -> bytes:
        return document_pdf.expense_pdf(expense, owner, logo_bytes)

    def generate_sales_quote_pdf(
        self, quote: Any, owner: Any = None, logo_bytes: bytes | None = None
    ) -> bytes:
        return document_pdf.sales_quote_pdf(quote, owner, logo_bytes)

    def generate_list_pdf(self, **card: Any) -> bytes:
        """One card of a vendor: its orders, payments or bills."""
        return document_pdf.vendor_card_pdf(**card)
