"""Text people type is printed on PDFs as typed, never read as markup.

ReportLab parses paragraph text as markup. Unescaped, ``Nut <M8>`` printed as
"Nut", a stray ``</b>`` stopped the document, and ``<img src="...">`` put a
file from the server's disk into it.
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as Obj

import pytest
from PIL import Image
from pypdf import PdfReader

from app.common.pdf import DocumentPDFGenerator
from app.common.statement_pdf import vendor_statement_pdf

DAY = date(2026, 6, 18)
TEN = Decimal("10.00")


class Typed:
    """Hands out hostile text with a marker per field, so none can be missed."""

    def __init__(self, image: str) -> None:
        self._image = image
        self.values: list[str] = []

    def __call__(self, field: str) -> str:
        value = f'<M8> & </b>&lt; <img src="{self._image}" width="5"/> {field}'
        self.values.append(value)
        return value

    def note(self, field: str) -> str:
        """Short, for a place that cuts its text to fit one line."""
        value = f"<M8> & </b> {field}"
        self.values.append(value)
        return value


@pytest.fixture
def typed(tmp_path, monkeypatch) -> Typed:
    # A short relative path: statements cut very long addresses and notes.
    monkeypatch.chdir(tmp_path)
    Image.new("RGB", (4, 4), "red").save("x.png")
    return Typed("x.png")


def _owner(typed: Typed) -> Obj:
    return Obj(
        full_name=typed("ownername"),
        document_name=typed("docname"),
        tagline=typed("tagline"),
        email=typed("owneremail"),
        location_watermark=typed("street"),
        address=typed("postal"),
        city=typed("ownercity"),
        country="KE",
        tax_pin=None,
        payment_details={
            "mpesa": {"paybill": "123", "account": "A1", "name": "Till"},
        },
    )


def _items(typed: Typed) -> list[Obj]:
    return [
        Obj(
            line_number=1,
            item_name=typed("item"),
            description=typed("itemdescription"),
            quantity=TEN,
            unit_price=TEN,
            line_total=TEN,
            tax_type="vat_16",
        )
    ]


def _sale(typed: Typed, **extra) -> Obj:
    return Obj(
        customer=Obj(
            display_name=typed("customer"),
            address=typed("customeraddress"),
            city=typed("customercity"),
            country="KE",
        ),
        transaction_date=DAY,
        due_date=DAY,
        currency="KES",
        line_items=_items(typed),
        subtotal=TEN,
        discount_type=None,
        discount_amount=None,
        discount_percentage=None,
        tax_total=TEN,
        total_due=TEN,
        notes=typed("notes"),
        terms_and_conditions=typed("terms"),
        vat_enabled=True,
        vat_rate=Decimal("0.16"),
        vat_compliance_ref="<P051> & Co",
        **extra,
    )


def _order(typed: Typed) -> Obj:
    return Obj(
        vendor_id="v1",
        vendor=Obj(
            vendor_name=typed("vendor"),
            address=typed("vendoraddress"),
            city=typed("vendorcity"),
            country="KE",
        ),
        po_reference="PO-000020",
        vendor_reference=typed("vendorquote"),
        order_date=DAY,
        delivery_date=DAY,
        currency="KES",
        subtotal=TEN,
        tax_total=TEN,
        total=TEN,
        discount_percentage=TEN,
        discount_value=TEN,
        line_items=_items(typed),
        notes=typed("notes"),
        terms_and_conditions=typed("terms"),
        vat_enabled=True,
        vat_rate=Decimal("0.16"),
        vat_compliance_ref="P051",
    )


def _invoice(typed: Typed, owner: Obj) -> bytes:
    invoice = _sale(typed, invoice_reference="INV-1", invoice_number="INV-1")
    return DocumentPDFGenerator().generate_invoice_pdf(invoice, owner)


def _quote(typed: Typed, owner: Obj) -> bytes:
    quote = _sale(typed, quote_reference="QUO-1", quote_number="QUO-1")
    return DocumentPDFGenerator().generate_quote_pdf(quote, owner)


def _purchase_order(typed: Typed, owner: Obj) -> bytes:
    return DocumentPDFGenerator().generate_purchase_order_pdf(_order(typed), owner)


def _expense(typed: Typed, owner: Obj) -> bytes:
    expense = _order(typed)
    expense.expense_reference = "EXP-0001"
    expense.expense_date = expense.due_date = DAY
    expense.category = typed.note("category")
    expense.total_due = expense.balance_due = expense.amount_paid = TEN
    # An expense has no terms of its own.
    typed.values = [value for value in typed.values if not value.endswith("terms")]
    return DocumentPDFGenerator().generate_expense_pdf(expense, owner)


def _sales_quote(typed: Typed, owner: Obj) -> bytes:
    quote = Obj(
        quote_number="QTE-20260618-001",
        quote_date=DAY,
        valid_until=DAY,
        currency="USD",
        annual_discount_pct=TEN,
        list_total=TEN * 2,
        annual_total=TEN,
        one_off_total=Decimal("0.00"),
        notes=typed("notes"),
        lines=[
            Obj(
                product_name=typed("product"),
                kind="seat",
                billing="annual",
                quantity=1,
                discount_pct=TEN,
                unit_price=TEN,
                line_total=TEN,
            )
        ],
        deal=Obj(
            owner=Obj(first_name=typed.note("repfirst"), last_name=typed.note("rep")),
            company=Obj(
                name=typed("company"),
                contact=typed("contact"),
                email=typed("companyemail"),
                tenant_domain=typed("tenant"),
            ),
        ),
    )
    return DocumentPDFGenerator().generate_sales_quote_pdf(quote, owner)


def _vendor_statement(typed: Typed, owner: Obj) -> bytes:
    entry = {"transaction_date": DAY, "amount": TEN, "payment": TEN, "balance": TEN}
    statement = Obj(
        statement_number="VST-0001-20260618",
        currency="KES",
        vendor=Obj(
            vendor_name=typed("vendor"),
            address=typed("vendoraddress"),
            city=typed("vendorcity"),
            tax_id_pin=typed("vendorpin"),
            vendor_code="VEN-0001",
            payment_terms_days=30,
            currency="KES",
        ),
        period_start=DAY,
        period_end=DAY,
        summary=Obj(
            opening_balance=TEN, invoiced_amount=TEN, amount_paid=TEN, balance_due=TEN
        ),
        overdue_amount=TEN,
        vendor_credit=Decimal("0.00"),
        transactions=[
            Obj(
                source_type="expense",
                reference="EXP-0001",
                detail=typed.note("detail"),
                expense_reference=None,
                **entry,
            ),
            Obj(
                source_type="expense_payment",
                reference="VP-0001",
                detail=None,
                expense_reference=typed.note("paidexpense"),
                **entry,
            ),
        ],
        outstanding_expenses=[
            Obj(
                expense_reference=typed("openexpense"),
                expense_date=DAY,
                due_date=DAY,
                total=TEN,
                balance=TEN,
                days_overdue=0,
            )
        ],
    )
    return vendor_statement_pdf(statement, owner)


def _vendor_list(typed: Typed, owner: Obj) -> bytes:
    return DocumentPDFGenerator().generate_list_pdf(
        title="Bills",
        vendor=Obj(vendor_name=typed("vendor")),
        period_start=DAY,
        period_end=DAY,
        items=[
            Obj(
                ref_no=typed("reference"),
                transaction_date=DAY,
                amount=TEN,
                payment_state="paid",
            )
        ],
        totals={},
        currency="KES",
        owner=owner,
    )


def _squash(text: str) -> str:
    """Without whitespace, so where a line wrapped does not matter."""
    return "".join(text.split())


@pytest.mark.parametrize(
    "build",
    [
        _invoice,
        _quote,
        _purchase_order,
        _expense,
        _sales_quote,
        _vendor_statement,
        _vendor_list,
    ],
)
def test_typed_text_is_printed_as_typed(build, typed):
    reader = PdfReader(io.BytesIO(build(typed, _owner(typed))))

    printed = _squash("".join(page.extract_text() for page in reader.pages))
    missing = [value for value in typed.values if _squash(value) not in printed]
    assert missing == []
    assert [image for page in reader.pages for image in page.images] == []


def test_payment_details_are_not_escaped_twice(typed):
    owner = _owner(typed)
    owner.payment_details = {"mpesa": {"paybill": "123", "account": "R&D <1>"}}

    reader = PdfReader(io.BytesIO(_invoice(typed, owner)))

    printed = _squash("".join(page.extract_text() for page in reader.pages))
    assert "R&D<1>" in printed
    assert "KRAPIN:<P051>&Co" in printed
