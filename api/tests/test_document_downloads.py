"""PDF downloads: named by the number, scoped, and true to what was issued."""

import io
from decimal import Decimal

import pytest
from pypdf import PdfReader
from reportlab.platypus import Paragraph

from app.common import pdf_layout
from app.modules.customers.service import CustomerService
from app.modules.products.models import Product
from tests.conftest import USING_POSTGRES, auth_headers, create_organisation
from tests.desk import (
    join,
    make_company,
    make_deal,
    make_person,
    make_sales_quote,
    save_settings,
)
from tests.purchase_helpers import make_expense, make_vendor
from tests.sales_helpers import line, make_customer, make_invoice, make_quote

pytestmark = pytest.mark.skipif(not USING_POSTGRES, reason="needs PostgreSQL")


@pytest.fixture
def person(db):
    return make_person(db)


@pytest.fixture
def download(client, db, person):
    """The text of a document's PDF and its file name."""

    def _download(path, status=200, organisation=None):
        db.commit()
        db.expire_all()
        headers = (
            auth_headers(person, organisation) if organisation else auth_headers(person)
        )
        found = client.get(f"/api/v1{path}/pdf", headers=headers)
        assert found.status_code == status, found.text
        if status != 200:
            return None
        assert found.headers["content-type"] == "application/pdf"
        pages = PdfReader(io.BytesIO(found.content)).pages
        name = found.headers["content-disposition"].split('filename="')[1].rstrip('"')
        return "\n".join(page.extract_text() for page in pages), name

    return _download


def test_files_are_named_by_the_short_number(db, download):
    customer = make_customer(db)
    invoice, quote = make_invoice(db, customer), make_quote(db, customer)
    for path, number, dated in (
        (f"/invoices/{invoice.id}", invoice.invoice_reference, invoice.invoice_number),
        (f"/quotes/{quote.id}", quote.quote_reference, quote.quote_number),
    ):
        text, name = download(path)
        assert name == f"{number}.pdf"
        assert number in text
        assert dated not in text


def test_an_expense_has_a_receipt(db, person, download):
    vendor = make_vendor(db, "Savanna Cloud")
    expense = make_expense(db, vendor, lines=[line("250.00")])
    text, name = download(f"/expenses/{expense.id}")
    assert name == f"{expense.expense_reference}.pdf"
    assert "Savanna Cloud" in text and "250.00" in text
    assert "Payment Information" not in text

    beta = create_organisation(db, "Beta", "beta")
    join(db, person, beta)
    download(f"/expenses/{expense.id}", status=404, organisation=beta.id)


def test_a_sales_desk_quotation_prints_its_stored_prices(db, person, download):
    product = Product(name="Premium", usd_price=Decimal("10.00"), position=1)
    db.add(product)
    db.flush()
    deal = make_deal(db, person, make_company(db, "Baobab Hotels"))
    quote = make_sales_quote(db, person, deal, ("Premium", 5))
    stored = f"{quote.annual_total:,.2f}"
    product.usd_price = Decimal("99.00")

    text, name = download(f"/sales-desk/quotes/{quote.id}")
    assert name == f"{quote.quote_number}.pdf"
    assert "Baobab Hotels" in text and stored in text
    assert "VAT" in text and "99.00" not in text
    assert "Payment Information" not in text


def test_an_issued_invoice_keeps_the_colours_it_was_issued_with(
    db, download, monkeypatch
):
    used = []
    real = pdf_layout.build_document

    def spy(*args, **kwargs):
        used.append(pdf_layout.primary_colour().hexval())
        return real(*args, **kwargs)

    monkeypatch.setattr("app.common.document_pdf.build_document", spy)
    save_settings(db, "colours", secondary="#123456")
    issued = make_invoice(db, make_customer(db), sent=True)
    save_settings(db, "colours", secondary="#654321")
    draft = make_invoice(db, make_customer(db))

    download(f"/invoices/{issued.id}")
    download(f"/invoices/{draft.id}")
    assert used == ["0x123456", "0x654321"]


def test_statements_use_the_short_number(db):
    customer = make_customer(db)
    invoice = make_invoice(db, customer, sent=True)
    (section,) = CustomerService(db).generate_statement(customer.id).sections
    assert section.transactions[-1].reference == invoice.invoice_reference
    assert section.outstanding_invoices[0].invoice_number == invoice.invoice_reference


@pytest.mark.no_db
def test_headings_come_once_a_page_however_tall_the_rows_are():
    tall = "<br/>".join(["A deliverable"] * 12)
    for rows in ([tall] * 20, [tall * 10], ["Short", tall * 10, "Short"]):
        cells = [
            [Paragraph(text, pdf_layout.BODY)] for text in ("Scope heading", *rows)
        ]
        content = pdf_layout.build_document(
            [pdf_layout.rows_table(cells, [pdf_layout.WIDTH])], title="Long"
        )
        pages = PdfReader(io.BytesIO(content)).pages
        assert len(pages) > 1
        assert [page.extract_text().count("Scope heading") for page in pages] == [
            1
        ] * len(pages)
