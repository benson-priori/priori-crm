"""Sales Desk quotes: write, send, answer, and sync to Business Central."""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import func
from sqlalchemy.orm import Query

from app.common import tenancy
from app.common.audit import record_audit_event
from app.common.currencies import require_enabled
from app.common.database import assert_version, lock_rows
from app.common.dependencies import ensure_module_enabled
from app.common.document_email import (
    DocumentEmailDraft,
    DocumentMailer,
    DocumentSendRequest,
    SentEmail,
    amount,
    long_day,
    recipient_address,
)
from app.common.document_service import (
    ServiceBase,
    StateMachineMixin,
    document_settings,
    sender_name,
)
from app.common.downloads import pdf_file_name
from app.common.email_outbox import EmailedDocument
from app.common.exceptions import BadRequestException, NotFoundException
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.pdf_renderer import DocumentPdfRenderer
from app.common.reporting_time import reporting_date
from app.common.search import build_search_clause
from app.constants.enums import (
    DealStage,
    ModuleKey,
    ProductKind,
    ProductStatus,
    SalesQuoteBilling,
    SalesQuoteDisplayStatus,
    SalesQuoteStatus,
    TaxTreatment,
    TaxType,
)
from app.modules.companies.models import Company
from app.modules.companies.service import CompanyService
from app.modules.customers.models import CustomerBillingProfile
from app.modules.deals.models import Deal
from app.modules.deals.service import DealService
from app.modules.members.schemas import PersonResponse
from app.modules.products import catalogue
from app.modules.quotes.models import Quote
from app.modules.quotes.schemas import QuoteCreate, QuoteLineItemCreate
from app.modules.quotes.service import QuoteService
from app.modules.sales_quotes import pricing
from app.modules.sales_quotes.models import SalesQuote, SalesQuoteLine
from app.modules.sales_quotes.schemas import (
    SalesQuoteCompany,
    SalesQuoteCounts,
    SalesQuoteCreate,
    SalesQuoteDeal,
    SalesQuoteLineInput,
    SalesQuoteLineResponse,
    SalesQuotePreview,
    SalesQuotePreviewRequest,
    SalesQuoteResponse,
    SalesQuoteSave,
    SalesQuoteSummary,
    SalesQuoteTotals,
    SyncedQuote,
)
from app.modules.settings import cache

#: A first quote moves a deal from one of these to Proposal & Quote.
_BEFORE_PROPOSAL = (DealStage.ACTIVATION.value, DealStage.QUALIFICATION.value)

_AUDITED = (
    "quote_number",
    "deal_id",
    "currency",
    "valid_until",
    "status",
    "annual_total",
    "one_off_total",
    "synced_quote_id",
)


_CAN_BE_EMAILED = (
    SalesQuoteStatus.DRAFT,
    SalesQuoteStatus.SENT,
    SalesQuoteStatus.ACCEPTED,
)


class SalesQuoteService(StateMachineMixin, ServiceBase):
    """Every read and write of Sales Desk quotes.

    A write locks the deal first and the quote second, as deleting a deal does,
    so two people working on one deal wait for each other.
    """

    _document_noun = "quote"

    ALLOWED_TRANSITIONS: ClassVar[dict[SalesQuoteStatus, list[SalesQuoteStatus]]] = {
        SalesQuoteStatus.DRAFT: [SalesQuoteStatus.SENT],
        SalesQuoteStatus.SENT: [SalesQuoteStatus.ACCEPTED, SalesQuoteStatus.DECLINED],
        SalesQuoteStatus.ACCEPTED: [SalesQuoteStatus.SYNCED],
        SalesQuoteStatus.DECLINED: [],
        # Deleting the Business Central draft takes the sync back.
        SalesQuoteStatus.SYNCED: [SalesQuoteStatus.ACCEPTED],
    }

    # Write

    def create(self, data: SalesQuoteCreate) -> SalesQuote:
        """Quote an open deal, which moves it to Proposal & Quote if it was
        before that."""
        deal = self._deals().lock(data.deal_id)
        quote = self._new_draft(deal, data)
        if deal.stage in _BEFORE_PROPOSAL:
            self._deals().move(deal.id, DealStage.PROPOSAL_QUOTE)
        return quote

    def duplicate(self, quote_id: uuid.UUID) -> SalesQuote:
        """Copy a quote into a new draft dated today, at today's prices."""
        original = self.get_by_id(quote_id)
        deal = self._deals().lock(original.deal_id)
        return self._new_draft(
            deal,
            SalesQuoteSave(
                currency=original.currency,
                lines=[
                    SalesQuoteLineInput(
                        product_id=line.product_id,
                        quantity=line.quantity,
                        billing=SalesQuoteBilling(line.billing),
                        discount_pct=line.discount_pct,
                    )
                    for line in original.lines
                ],
                notes=original.notes,
                update_deal_value=False,
            ),
            keep_products={line.product_id for line in original.lines},
        )

    def _new_draft(
        self,
        deal: Deal,
        data: SalesQuoteSave,
        keep_products: Iterable[uuid.UUID] = (),
    ) -> SalesQuote:
        if not deal.is_open:
            raise BadRequestException(
                detail="Only an open deal can be quoted.", field="deal_id"
            )
        quote = SalesQuote(
            # Shared with the Business Central quotes: no number is used twice.
            quote_number=QuoteService(self._db).next_quote_number(),
            deal_id=deal.id,
            status=SalesQuoteStatus.DRAFT.value,
            quote_date=reporting_date(),
            created_by=self.actor_id,
        )
        self._fill(quote, deal, data, keep_products)
        self._db.add(quote)
        self._db.flush()
        self._log(deal, f"Created quote {quote.quote_number}")
        self._audit(quote, "created")
        return quote

    def update(
        self, quote_id: uuid.UUID, data: SalesQuoteSave, expected_version: int
    ) -> SalesQuote:
        """Save a draft again, at today's prices."""
        deal, quote = self._locked(quote_id)
        assert_version(self._db, SalesQuote, quote_id, expected_version)
        self._require_draft(quote, "changed")
        before = self._snapshot(quote)
        kept = {line.product_id for line in quote.lines}
        quote.lines = []
        self._db.flush()
        self._fill(quote, deal, data, kept)
        quote.version += 1
        self._db.flush()
        self._audit(quote, "updated", before=before)
        return quote

    def delete(self, quote_id: uuid.UUID) -> None:
        """Delete a draft."""
        deal, quote = self._locked(quote_id)
        self._require_draft(quote, "deleted")
        number = quote.quote_number
        self._delete(quote)
        self._log(deal, f"Deleted draft quote {number}")

    def delete_drafts_of(self, deal: Deal) -> None:
        """Make way for deleting a locked deal. Refuses if a quote was sent."""
        quotes = self._db.query(SalesQuote).filter(SalesQuote.deal_id == deal.id).all()
        if any(quote.status != SalesQuoteStatus.DRAFT for quote in quotes):
            raise BadRequestException(
                detail="This deal has a quote that is no longer a draft.",
                field="quotes",
            )
        for quote in quotes:
            self._delete(quote)

    def _delete(self, quote: SalesQuote) -> None:
        self._audit(quote, "hard_deleted", before=self._snapshot(quote))
        self._db.delete(quote)
        self._db.flush()

    def _fill(
        self,
        quote: SalesQuote,
        deal: Deal,
        data: SalesQuoteSave,
        keep_products: Iterable[uuid.UUID],
    ) -> None:
        """Put what was sent on a draft, with its prices and totals."""
        currency = data.currency or deal.currency
        require_enabled(self._db, currency)
        valid_until = data.valid_until or quote.quote_date + self._validity()
        if valid_until < quote.quote_date:
            raise BadRequestException(
                detail="Choose a date on or after the quote date.", field="valid_until"
            )
        lines, totals = self._price(data.lines, currency, keep_products)
        quote.currency = currency
        quote.valid_until = valid_until
        quote.notes = (data.notes or "").strip() or None
        quote.annual_discount_pct = self._annual_discount()
        quote.list_total = totals.list_total
        quote.annual_total = totals.annual_total
        quote.one_off_total = totals.one_off_total
        quote.lines = lines
        if (
            data.update_deal_value
            and deal.is_open
            and currency == deal.currency
            and totals.annual_total > 0
        ):
            self._deals().set_value(deal, totals.annual_total)

    def _validity(self) -> timedelta:
        return timedelta(days=cache.load(self._db).documents.quote_valid_days)

    # Pricing

    def preview(self, data: SalesQuotePreviewRequest) -> SalesQuotePreview:
        """What these lines would cost. Nothing is saved."""
        require_enabled(self._db, data.currency)
        saved = self.get_by_id(data.quote_id).lines if data.quote_id else []
        lines, totals = self._price(
            data.lines, data.currency, {line.product_id for line in saved}
        )
        return SalesQuotePreview(
            **_totals(
                data.currency,
                self._annual_discount(),
                totals.list_total,
                totals.annual_total,
                totals.one_off_total,
            ),
            lines=[SalesQuoteLineResponse.model_validate(line) for line in lines],
        )

    def _annual_discount(self) -> Decimal:
        return round(cache.load(self._db).sales_desk.annual_billing_discount_pct, 2)

    def _price(
        self,
        lines: list[SalesQuoteLineInput],
        currency: str,
        keep_products: Iterable[uuid.UUID] = (),
    ) -> tuple[list[SalesQuoteLine], pricing.QuoteTotals]:
        """The lines at today's prices.

        A product must be active, except one the quote already had.
        """
        products = catalogue.by_id(self._db, [line.product_id for line in lines])
        kept = set(keep_products)
        rate = cache.load(self._db).units_per_usd(currency)
        annual_discount = self._annual_discount()
        rows: list[SalesQuoteLine] = []
        prices: list[pricing.LinePrice] = []
        for number, line in enumerate(lines, start=1):
            product = products.get(line.product_id)
            if product is None:
                raise BadRequestException(
                    detail=f"Line {number}: this product does not exist.",
                    field="lines",
                )
            if product.status != ProductStatus.ACTIVE and product.id not in kept:
                raise BadRequestException(
                    detail=f"Line {number}: {product.name} is not for sale any more.",
                    field="lines",
                )
            billing = _billing_of(product, line.billing)
            price = pricing.price_line(
                kind=ProductKind(product.kind),
                list_price=product.price_in(currency, rate),
                billing=billing,
                quantity=line.quantity,
                discount_pct=line.discount_pct,
                annual_discount_pct=annual_discount,
            )
            prices.append(price)
            rows.append(
                SalesQuoteLine(
                    line_number=number,
                    product_id=product.id,
                    product_name=product.name,
                    kind=ProductKind(product.kind).value,
                    billing=billing.value,
                    quantity=line.quantity,
                    discount_pct=round(line.discount_pct, 2),
                    list_price=price.list_price,
                    unit_price=price.unit_price,
                    list_total=price.list_total,
                    line_total=price.line_total,
                )
            )
        return rows, pricing.add_up(prices)

    # Status

    def mark_sent(self, quote_id: uuid.UUID) -> SalesQuote:
        """Record that the customer has the quote."""
        deal, quote = self._locked(quote_id)
        if quote.status == SalesQuoteStatus.DRAFT and quote.is_expired:
            raise BadRequestException(
                detail="This quote has expired. Choose a later valid-until date.",
                field="valid_until",
            )
        self._record_status(
            deal, quote, SalesQuoteStatus.SENT, sent_at=datetime.now(UTC)
        )
        return quote

    def email_draft(self, quote_id: uuid.UUID) -> DocumentEmailDraft:
        """The email as it would be sent now. Nothing changes."""
        return self._email_draft(self.get_by_id(quote_id))

    def send(self, quote_id: uuid.UUID, request: DocumentSendRequest) -> SentEmail:
        """Email the quote to the company, marking a draft as sent.

        One already sent or accepted keeps its status. The commit releases the
        locks before the email goes out (see ``document_email``).
        """
        deal, quote = self._locked(quote_id)
        if quote.status not in _CAN_BE_EMAILED:
            raise BadRequestException(
                detail=f"A {quote.status} quote cannot be sent.", field="status"
            )
        if quote.status != SalesQuoteStatus.DRAFT and quote.is_expired:
            raise BadRequestException(
                detail="This quote has expired. Make a new one to send.",
                field="status",
            )
        draft = self._email_draft(quote)
        recipient = recipient_address(request.to_email, draft.to_email, "company")
        if quote.status == SalesQuoteStatus.DRAFT:
            self.mark_sent(quote_id)
        mailer = DocumentMailer(self._db, self.actor_id)
        row, repeated = mailer.queue(
            EmailedDocument.SALES_QUOTE,
            quote.id,
            number=quote.quote_number,
            recipient=recipient,
            subject=request.subject or draft.subject,
            body=request.body or draft.body,
            attach_pdf=request.attach_pdf,
        )
        if not repeated:
            self._log(deal, f"Quote {quote.quote_number} emailed to {recipient}")
        self._db.commit()
        return mailer.deliver(row, repeated=repeated)

    def _email_draft(self, quote: SalesQuote) -> DocumentEmailDraft:
        company, sender = quote.deal.company, sender_name(self._db)
        total = amount(quote.currency, quote.annual_total + quote.one_off_total)
        body = f"""\
Dear {company.contact or company.name},

Please find attached our quotation {quote.quote_number} for {total}, excluding VAT.

Valid until: {long_day(quote.valid_until)}

{document_settings(self._db).quote_message or "Thank you for considering our proposal."}

Best regards,
{sender}
"""
        return DocumentEmailDraft(
            to_email=company.email,
            subject=f"Quotation {quote.quote_number} from {sender}",
            body=body,
            attachment_name=pdf_file_name(quote.quote_number),
        )

    def accept(self, quote_id: uuid.UUID) -> SalesQuote:
        """The customer said yes, which moves an open deal to Negotiation."""
        deal, quote = self._locked(quote_id)
        self._record_status(
            deal, quote, SalesQuoteStatus.ACCEPTED, answered_at=datetime.now(UTC)
        )
        if deal.is_open:
            self._deals().move(deal.id, DealStage.NEGOTIATION)
        return quote

    def decline(self, quote_id: uuid.UUID) -> SalesQuote:
        """The customer said no. The deal stays where it is."""
        deal, quote = self._locked(quote_id)
        self._record_status(
            deal, quote, SalesQuoteStatus.DECLINED, answered_at=datetime.now(UTC)
        )
        return quote

    def _record_status(
        self, deal: Deal, quote: SalesQuote, status: SalesQuoteStatus, **stamps: Any
    ) -> None:
        before = self._snapshot(quote)
        self._transition(quote, status)
        for name, value in stamps.items():
            setattr(quote, name, value)
        self._db.flush()
        self._log(deal, f"Quote {quote.quote_number} marked as {status.value}")
        self._audit(quote, status.value, before=before)

    # Business Central

    def sync(self, quote_id: uuid.UUID) -> SalesQuote:
        """Make a draft Business Central quote from an accepted one.

        Safe to repeat: the quote stays locked while it is synced, and one that
        is synced already comes back as it is. A company that is not a customer
        yet becomes one. The draft is billed in the quote's currency.
        """
        organisation_id = tenancy.require_organisation_id(self._db)
        for module in (ModuleKey.CUSTOMERS, ModuleKey.QUOTES):
            ensure_module_enabled(self._db, organisation_id, module)

        deal, quote = self._locked(quote_id)
        if quote.status == SalesQuoteStatus.SYNCED:
            return quote
        if quote.status != SalesQuoteStatus.ACCEPTED:
            raise BadRequestException(
                detail="Only an accepted quote can be synced.", field="status"
            )
        require_enabled(self._db, quote.currency)
        profile = CompanyService(
            self._db, current_user=self._current_user
        ).ensure_customer(deal.company_id, quote.currency)
        draft = self._make_draft(quote, deal, profile)

        before = self._snapshot(quote)
        quote.synced_quote_id = draft.id
        quote.synced_at = datetime.now(UTC)
        self._transition(quote, SalesQuoteStatus.SYNCED)
        self._db.flush()
        self._db.refresh(quote, ["synced_quote"])
        self._log(
            deal,
            f"Synced {quote.quote_number} to Business Central as "
            f"{draft.quote_reference}",
        )
        self._audit(quote, "synced", before=before)
        return quote

    def _make_draft(
        self, quote: SalesQuote, deal: Deal, profile: CustomerBillingProfile
    ) -> Quote:
        tax_type = TaxTreatment(profile.tax_treatment).tax_type
        # A line given away has no place on an accounting document.
        items = [
            QuoteLineItemCreate(
                **_draft_line(line, quote.annual_discount_pct, tax_type)
            )
            for line in quote.lines
            if line.line_total > 0
        ]
        if not items:
            raise BadRequestException(
                detail="Every line of this quote is free, so there is nothing to bill.",
                field="lines",
            )
        today = reporting_date()
        still_valid = quote.valid_until > today
        return QuoteService(self._db, current_user=self._current_user).create(
            QuoteCreate(
                customer_id=profile.customer_id,
                transaction_date=today,
                due_date=quote.valid_until if still_valid else today + self._validity(),
                currency=quote.currency,
                line_items=items,
                rfq_rfp_number=quote.quote_number,
                notes=quote.notes,
                # The lines carry the tax, so none is added on the whole.
                vat_enabled=False,
            ),
            user_id=self.actor_id,
            deal_id=deal.id,
        )

    def release(self, business_central_quote_id: uuid.UUID) -> None:
        """Before a Business Central draft is deleted: the quote it came from,
        if any, is accepted again and can be synced once more."""
        found = (
            self._db.query(SalesQuote.id)
            .filter(SalesQuote.synced_quote_id == business_central_quote_id)
            .scalar()
        )
        if found is None:
            return
        deal, quote = self._locked(found)
        before = self._snapshot(quote)
        self._transition(quote, SalesQuoteStatus.ACCEPTED)
        quote.synced_quote_id = quote.synced_at = None
        self._db.flush()
        self._db.refresh(quote, ["synced_quote"])
        self._log(
            deal, f"The Business Central draft of {quote.quote_number} was deleted"
        )
        self._audit(quote, "unsynced", before=before)

    # Read

    def get_by_id(self, quote_id: uuid.UUID) -> SalesQuote:
        quote = self._db.query(SalesQuote).filter(SalesQuote.id == quote_id).first()
        if quote is None:
            raise self._missing(quote_id)
        return quote

    def generate_pdf_for_download(
        self, quote_id: uuid.UUID
    ) -> tuple[bytes, SalesQuote]:
        """The quote as a PDF at its stored prices, with the quote for the name."""
        quote = self.get_by_id(quote_id)
        return DocumentPdfRenderer(self._db).render_sales_quote(quote), quote

    def _locked(self, quote_id: uuid.UUID) -> tuple[Deal, SalesQuote]:
        """The quote and its deal, locked until the transaction ends."""
        deal = self._deals().lock(self.get_by_id(quote_id).deal_id)
        quote = next(iter(lock_rows(self._db, SalesQuote, quote_id)), None)
        if quote is None:
            raise self._missing(quote_id)
        return deal, quote

    @staticmethod
    def _missing(quote_id: uuid.UUID) -> NotFoundException:
        return NotFoundException(
            detail=f"Sales Desk quote with ID '{quote_id}' not found",
            resource="sales_quote",
        )

    def list_quotes(
        self,
        params: PaginationParams,
        filters: dict[str, Any],
        status: SalesQuoteDisplayStatus | None = None,
    ) -> PaginatedResponse[SalesQuoteSummary]:
        """Quotes, newest first."""
        query = self._filtered(self._db.query(SalesQuote), **filters)
        if status is not None:
            query = query.filter(SalesQuote.display_status() == status.value)
        total = query.count() if params.with_total else None
        rows = (
            query.order_by(SalesQuote.quote_date.desc(), SalesQuote.quote_number.desc())
            .offset(params.offset)
            .limit(params.fetch_limit)
            .all()
        )
        return PaginatedResponse.create_from_window(
            [SalesQuoteSummary(**self._summary(quote)) for quote in rows],
            params,
            total=total,
        )

    def counts(self, filters: dict[str, Any]) -> SalesQuoteCounts:
        status = SalesQuote.display_status()
        rows = self._filtered(
            self._db.query(status, func.count(SalesQuote.id)), **filters
        ).group_by(status)
        counts = {row[0]: row[1] for row in rows}
        return SalesQuoteCounts(
            all=sum(counts.values()),
            **{s.value: counts.get(s.value, 0) for s in SalesQuoteDisplayStatus},
        )

    @staticmethod
    def _filtered(
        query: Query,
        *,
        deal_id: uuid.UUID | None = None,
        company_id: uuid.UUID | None = None,
        owner_id: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        currency: str | None = None,
        search: str | None = None,
    ) -> Query:
        query = query.join(Deal, Deal.id == SalesQuote.deal_id)
        if deal_id is not None:
            query = query.filter(SalesQuote.deal_id == deal_id)
        if company_id is not None:
            query = query.filter(Deal.company_id == company_id)
        if owner_id is not None:
            query = query.filter(Deal.owner_id == owner_id)
        if product_id is not None:
            query = query.filter(
                SalesQuote.lines.any(SalesQuoteLine.product_id == product_id)
            )
        if currency is not None:
            query = query.filter(SalesQuote.currency == currency)
        clause = build_search_clause(
            search or "", SalesQuote.quote_number, Deal.name, Company.name
        )
        if clause is not None:
            query = query.join(Company, Company.id == Deal.company_id).filter(clause)
        return query

    # Responses

    def build_response(self, quote: SalesQuote) -> SalesQuoteResponse:
        self._db.flush()
        return SalesQuoteResponse(
            **self._summary(quote),
            lines=[SalesQuoteLineResponse.model_validate(line) for line in quote.lines],
            notes=quote.notes,
            sent_at=quote.sent_at,
            answered_at=quote.answered_at,
            synced_at=quote.synced_at,
            can_edit=quote.status == SalesQuoteStatus.DRAFT,
            can_duplicate=quote.deal.is_open,
        )

    @staticmethod
    def _summary(quote: SalesQuote) -> dict[str, Any]:
        deal, synced = quote.deal, quote.synced_quote
        return {
            **_totals(
                quote.currency,
                quote.annual_discount_pct,
                quote.list_total,
                quote.annual_total,
                quote.one_off_total,
            ),
            "id": quote.id,
            "quote_number": quote.quote_number,
            "deal": SalesQuoteDeal(
                id=deal.id, deal_number=deal.deal_number, name=deal.name
            ),
            "company": SalesQuoteCompany(id=deal.company.id, name=deal.company.name),
            "owner": PersonResponse.of(deal.owner),
            "status": SalesQuoteDisplayStatus.EXPIRED
            if quote.is_expired
            else SalesQuoteDisplayStatus(quote.status),
            "email_status": quote.email_status,
            "quote_date": quote.quote_date,
            "valid_until": quote.valid_until,
            "synced_quote": SyncedQuote(
                id=synced.id,
                quote_number=synced.quote_number,
                quote_reference=synced.quote_reference,
            )
            if synced
            else None,
            "created_at": quote.created_at,
            "updated_at": quote.updated_at,
            "version": quote.version,
        }

    # Rules and records

    def _deals(self) -> DealService:
        return DealService(self._db, current_user=self._current_user)

    def _log(self, deal: Deal, note: str) -> None:
        self._deals().log_quote(deal, note)

    @staticmethod
    def _require_draft(quote: SalesQuote, action: str) -> None:
        if quote.status != SalesQuoteStatus.DRAFT:
            raise BadRequestException(
                detail=f"Only a draft can be {action}. Duplicate it to make changes.",
                field="status",
            )

    @staticmethod
    def _snapshot(quote: SalesQuote) -> dict[str, Any]:
        values = {name: getattr(quote, name) for name in _AUDITED}
        return {
            key: value if value is None else str(value) for key, value in values.items()
        }

    def _audit(
        self, quote: SalesQuote, action: str, before: dict[str, Any] | None = None
    ) -> None:
        record_audit_event(
            self._db,
            actor_id=self.actor_id,
            entity_type="sales_quote",
            entity_id=quote.id,
            action=action,
            before=before,
            after=None if action == "hard_deleted" else self._snapshot(quote),
        )


def _billing_of(
    product: catalogue.Product,
    asked: SalesQuoteBilling,
) -> SalesQuoteBilling:
    """A service is billed once; seats monthly or annually."""
    if not product.is_seat:
        return SalesQuoteBilling.ONCE
    if asked == SalesQuoteBilling.ONCE:
        raise BadRequestException(
            detail=f"{product.name} is billed monthly or annually.", field="lines"
        )
    return asked


def _totals(
    currency: str,
    annual_discount_pct: Decimal,
    list_total: Decimal,
    annual_total: Decimal,
    one_off_total: Decimal,
) -> dict[str, Any]:
    total = annual_total + one_off_total
    return SalesQuoteTotals(
        currency=currency,
        annual_discount_pct=annual_discount_pct,
        list_total=list_total,
        discount_total=list_total - total,
        annual_total=annual_total,
        one_off_total=one_off_total,
        total=total,
    ).model_dump()


def _draft_line(
    line: SalesQuoteLine, annual_discount_pct: Decimal, tax_type: TaxType
) -> dict[str, Any]:
    """A seat is billed per user for the year, a service per unit."""
    if line.kind == ProductKind.SEAT:
        billing = (
            f"Annual billing (-{annual_discount_pct.normalize():f}%)"
            if line.billing == SalesQuoteBilling.ANNUAL
            else "Monthly billing"
        )
        description = f"{billing}, per user for {pricing.MONTHS_PER_YEAR} months"
        unit_price = line.unit_price * pricing.MONTHS_PER_YEAR
    else:
        description = "One-off service"
        unit_price = line.unit_price
    return {
        "item_name": line.product_name,
        "description": description,
        "quantity": Decimal(line.quantity),
        "unit_price": unit_price,
        "tax_type": tax_type,
        "product_id": line.product_id,
    }
