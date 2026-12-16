"""Quote business logic with financial calculations and state machine."""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload, lazyload

from app.common.audit import record_audit_event, status_value
from app.common.database import assert_version
from app.common.document_service import document_settings
from app.common.exceptions import (
    BadRequestException,
    ConflictException,
    DatabaseException,
    NotFoundException,
    UnsyncedBillingProfileException,
)
from app.common.fx import usd_equivalent
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.sales_document import SalesDocumentService
from app.constants.enums import QuoteStatus
from app.modules.quotes.models import Quote, QuoteLineItem
from app.modules.quotes.queries import (
    QuoteExportQuery,
    QuoteStatisticsRepository,
    apply_quote_filters,
)
from app.modules.quotes.schemas import (
    QuoteCalculationResponse,
    QuoteCreate,
    QuoteFilterParams,
    QuoteStatusCounts,
    QuoteSummary,
    QuoteUpdate,
)

logger = logging.getLogger(__name__)


class QuoteService(SalesDocumentService):
    """
    Service layer for quote operations.

    Atomicity contract

    All mutating methods call self._db.flush() only. The request-scoped
    commit is owned by CommitOnSuccessRoute (app/common/routing.py), which
    commits before the response is sent; get_db()'s teardown commit is a
    safety net only, and rollback-on-exception still lives in get_db().
    Multi-step mutations use
    self._db.begin_nested() (SAVEPOINT) so inner failures roll back only
    the affected work, never the entire session.

    Race-condition contract

    Sequential identifier generation uses pg_advisory_xact_lock so only one
    transaction can enter the generation critical section per unique key.
    Unique DB constraints + retry loops serve as safety nets.

    Editable-field matrix
    The single, authoritative statement of which fields may change in which
    status. Enforced by ``Quote.is_editable``; mirrors the invoices policy.

      DRAFT     fully editable (customer, dates, currency, line items,
                discount, notes).
      SENT      fully editable, and audited. Like a draft, a Sales Desk
                quote keeps its deal's customer.
      APPROVED  read-only.
      INVOICED  read-only (converted; the invoice owns the figures).
      EXPIRED   read-only; duplicate it to quote again.
    """

    # Max retries for number collision (advisory lock makes this very rare)
    MAX_QUOTE_NUMBER_RETRIES = 3

    _document_noun = "quote"
    _reference_collision_markers = ("quote_number", "quote_reference")
    _email_terms: ClassVar[dict[str, str]] = {
        "noun": "quote",
        "date_label": "Valid until",
        "closing": "Thank you for considering our proposal.",
    }

    # Two-phase send wiring (DocumentSendMixin)
    _send_model = Quote
    _send_draft_status = QuoteStatus.DRAFT
    _send_sent_status = QuoteStatus.SENT

    # Line items (SalesDocumentService)
    _line_model = QuoteLineItem
    _line_parent = "quote_id"

    # Shared preview-totals + reference-retry wiring
    _calculation_response_cls = QuoteCalculationResponse
    MAX_REFERENCE_RETRIES = MAX_QUOTE_NUMBER_RETRIES

    # Formal state machine — enforced via _transition(). EXPIRED is derived
    # from the valid-until date (see Quote.status) and allows no move.
    ALLOWED_TRANSITIONS: ClassVar[dict[QuoteStatus, list[QuoteStatus]]] = {
        QuoteStatus.DRAFT: [QuoteStatus.SENT, QuoteStatus.APPROVED],
        # SENT must be APPROVED before it can be INVOICED — no direct
        # SENT -> INVOICED edge, so conversion can never skip approval
        QuoteStatus.SENT: [QuoteStatus.APPROVED],
        QuoteStatus.APPROVED: [QuoteStatus.INVOICED],
        # Back only when the draft invoice is deleted (release_invoice).
        QuoteStatus.INVOICED: [QuoteStatus.APPROVED],
        QuoteStatus.EXPIRED: [],
    }

    def create(
        self,
        data: QuoteCreate,
        user_id: uuid.UUID | None = None,
        deal_id: uuid.UUID | None = None,
    ) -> Quote:
        """Create a new quote with line items and automatic calculations.

        ``deal_id`` links the quote to the Sales Desk deal it was created from.
        It is set only by the deals prefill flow, never directly from the public create endpoint.
        Only such a quote may be in the customer's other billing currency.
        """
        values, lines = self._new_document(data, user_id)

        def _build() -> Quote:
            quote = Quote(
                quote_number=self.next_quote_number(),
                quote_reference=self._generate_quote_reference(),
                deal_id=deal_id,
                rfq_rfp_number=data.rfq_rfp_number,
                **values,
            )
            self._db.add(quote)
            self._db.flush()
            self._add_lines(quote, lines)
            return quote

        quote = self._with_reference_retry(_build, "quote")

        logger.info(
            "Created quote: %s",
            quote.quote_number,
            extra={
                "quote_id": str(quote.id),
                "customer_id": str(data.customer_id),
                "total_due": float(quote.total_due),
                "created_by": str(user_id) if user_id else None,
            },
        )
        return quote

    # READ

    # Single source of truth for quote filtering — module-level
    # in queries.py so QuoteExportQuery shares the identical function.
    _apply_filters = staticmethod(apply_quote_filters)

    def get_by_id(self, quote_id: uuid.UUID) -> Quote:
        """
        Retrieve quote by ID with all relationships loaded.

        Returns:
            Quote: Quote with line_items and customer
        """
        try:
            quote = (
                self._db.query(Quote)
                .options(
                    joinedload(Quote.line_items),
                    joinedload(Quote.customer),
                )
                .filter(Quote.id == quote_id)
                .first()
            )

            if not quote:
                raise NotFoundException(
                    detail=f"Quote with ID '{quote_id}' not found", resource="quote"
                )

            return quote

        except NotFoundException:
            raise
        except SQLAlchemyError as e:
            logger.exception(f"Database error retrieving quote {quote_id}")
            raise DatabaseException("Failed to retrieve quote") from e

    def get_by_number(self, quote_number: str) -> Quote:
        """
        Retrieve quote by quote number.
        """
        try:
            quote = (
                self._db.query(Quote)
                .options(
                    joinedload(Quote.line_items),
                    joinedload(Quote.customer),
                )
                .filter(Quote.quote_number == quote_number)
                .first()
            )

            if not quote:
                raise NotFoundException(
                    detail=f"Quote '{quote_number}' not found", resource="quote"
                )

            return quote

        except NotFoundException:
            raise
        except SQLAlchemyError as e:
            logger.exception(f"Database error retrieving quote {quote_number}")
            raise DatabaseException("Failed to retrieve quote") from e

    def list_quotes(
        self,
        params: PaginationParams,
        filters: QuoteFilterParams | None = None,
    ) -> PaginatedResponse[QuoteSummary]:
        """
        List quotes with pagination and filtering.
        """
        try:
            from sqlalchemy import and_

            from app.modules.customers.models import Customer, CustomerBillingProfile

            # Base query with customer join for display name; the billing
            # profile matching the quote currency is outer-joined for the
            # Sales Desk list's profile-code column (issue #44).
            query = (
                self._db.query(
                    Quote.id,
                    Quote.quote_number,
                    Quote.quote_reference,
                    Quote.customer_id,
                    Quote.deal_id,
                    Quote.transaction_date,
                    Quote.due_date,
                    Quote.status,
                    Quote.currency,
                    Quote.total_due,
                    Quote.created_at,
                    Customer.first_name,
                    Customer.last_name,
                    Customer.company_name,
                    Customer.customer_type,
                    CustomerBillingProfile.code.label("billing_profile_code"),
                )
                .join(Customer, Quote.customer_id == Customer.id)
                .outerjoin(
                    CustomerBillingProfile,
                    and_(
                        CustomerBillingProfile.customer_id == Quote.customer_id,
                        CustomerBillingProfile.currency == Quote.currency,
                    ),
                )
            )

            query = self._apply_filters(query, filters)

            # Count only when requested; over-fetch otherwise.
            total = query.count() if params.with_total else None

            results = (
                query.order_by(Quote.created_at.desc())
                .offset(params.offset)
                .limit(params.fetch_limit)
                .all()
            )

            items = []
            for row in results:
                if row.customer_type == "business" and row.company_name:
                    display_name = row.company_name
                else:
                    display_name = (
                        f"{row.first_name or ''} {row.last_name or ''}".strip()
                    )

                items.append(
                    QuoteSummary(
                        id=row.id,
                        quote_number=row.quote_number,
                        quote_reference=row.quote_reference,
                        customer_id=row.customer_id,
                        customer_name=display_name,
                        deal_id=row.deal_id,
                        transaction_date=row.transaction_date,
                        due_date=row.due_date,
                        status=row.status,
                        currency=row.currency,
                        total_due=row.total_due,
                        # Display-only conversion (common/fx.py) — never
                        # persisted, never part of document totals.
                        total_usd_equivalent=usd_equivalent(
                            row.total_due, row.currency
                        ),
                        billing_profile_code=row.billing_profile_code,
                        created_at=row.created_at,
                    )
                )

            logger.debug(
                f"Listed quotes (page {params.page}, total {total})",
                extra={
                    "page": params.page,
                    "per_page": params.per_page,
                    "total": total,
                    "filters": filters.model_dump() if filters else None,
                },
            )

            return PaginatedResponse.create_from_window(
                rows=items, params=params, total=total
            )

        except SQLAlchemyError as e:
            logger.exception("Database error listing quotes")
            raise DatabaseException("Failed to list quotes") from e

    def list_for_export(
        self,
        filters: QuoteFilterParams | None = None,
        include_line_items: bool = False,
        limit: int | None = None,
    ) -> list[Quote]:
        """Return full Quote ORM rows for Excel export, batch-loaded.

        Delegates to QuoteExportQuery.
        """
        return QuoteExportQuery(self._db).list(
            filters, include_line_items=include_line_items, limit=limit
        )

    def get_status_counts(self) -> QuoteStatusCounts:
        """Get counts of quotes by status.

        Delegates to QuoteStatisticsRepository.
        """
        return QuoteStatisticsRepository(self._db).status_counts()

    # UPDATE

    def update(
        self,
        quote_id: uuid.UUID,
        data: QuoteUpdate,
        expected_version: int,
    ) -> Quote:
        """
        Update an existing quote with optimistic locking.

        Drafts and sent quotes can be changed in full until they expire;
        changes to a sent quote are audited.
        """
        # Lock the row before checking status to serialize with transitions
        assert_version(self._db, Quote, quote_id, expected_version)

        quote = self.get_by_id(quote_id)

        self._refuse_expired(quote)
        if not quote.is_editable:
            raise BadRequestException(
                detail=f"Cannot edit quote in {quote.status} status", field="status"
            )

        changes = data.model_dump(exclude_unset=True, mode="python")
        if not changes:
            return quote  # No updates

        self._apply_edit(quote, changes)

        logger.info(
            f"Updated quote: {quote.quote_number}",
            extra={
                "quote_id": str(quote.id),
                "updated_fields": list(changes.keys()),
                "new_version": quote.version,
            },
        )

        return quote

    # STATUS TRANSITIONS & ACTIONS

    @staticmethod
    def _refuse_expired(quote: Quote) -> None:
        """An expired quote can only be duplicated (handoff §4)."""
        if quote.is_expired:
            raise BadRequestException(
                detail=(
                    "This quote expired on "
                    f"{quote.due_date.strftime('%d %B %Y')}. Duplicate it to "
                    "quote again."
                ),
                field="status",
            )

    def _capture_owner_snapshot(self, quote: Quote) -> None:
        """Stamp an immutable owner-header snapshot the first time issued."""
        if quote.owner_snapshot_id is not None:
            return
        from app.modules.owner.service import OwnerService

        snapshot = OwnerService(self._db).snapshot_current()
        quote.owner_snapshot_id = snapshot.id

    def _assert_billing_profile_synced(self, quote: Quote) -> None:
        """Sales Desk issue/finalize gate (issue #44, ADR 0010).

        A deal-linked quote posts to the customer billing profile matching
        its currency; it cannot be issued (sent) or finalized (approved /
        converted) while that profile has not been pushed to accounting.
        Raises the typed ``UnsyncedBillingProfileException`` (409) so the
        UI can offer the sync affordance.

        Deliberately scoped to deal-linked quotes (``deal_id`` set):
        standalone quotes predate billing profiles and keep their existing
        lifecycle. Profiles are created atomically with the customer and
        only deleted with it, so a deal-linked quote always finds one.
        Reads only column attributes, so it is safe on ``_get_locked``
        bare rows.
        """
        if quote.deal_id is None:
            return
        from app.modules.customers.models import CustomerBillingProfile

        profile = (
            self._db.query(CustomerBillingProfile)
            .filter(
                CustomerBillingProfile.customer_id == quote.customer_id,
                CustomerBillingProfile.currency == quote.currency,
            )
            .first()
        )
        if profile is not None and not profile.synced:
            raise UnsyncedBillingProfileException(profile.code, profile.currency)

    def mark_as_sent(
        self,
        quote_id: uuid.UUID,
        sent_at: datetime | None = None,
    ) -> Quote:
        """Mark quote as sent. Transitions: DRAFT → SENT.

        Locked load: serializes with send_quote and
        convert_to_invoice so a concurrent transition cannot race this one.
        """
        quote = self._get_locked(quote_id)
        self._refuse_expired(quote)
        self._assert_billing_profile_synced(quote)
        self._issue(quote, sent_at or datetime.now(UTC))
        logger.info(
            "Marked quote as sent: %s",
            quote.quote_number,
            extra={"quote_id": str(quote.id), "sent_at": quote.sent_at},
        )
        return quote

    def _validate_sendable(self, quote: Quote) -> None:
        """Reject sends for expired or converted quotes (DocumentSendMixin hook)."""
        self._refuse_expired(quote)
        if quote.status == QuoteStatus.INVOICED:
            raise BadRequestException(
                detail="Cannot send a quote that has already been converted to an invoice",
                field="status",
            )
        # Deal-linked quotes cannot be issued against an unsynced profile.
        self._assert_billing_profile_synced(quote)

    def send_quote(
        self,
        quote_id: uuid.UUID,
        to_email: str | None = None,
        subject: str | None = None,
        body: str | None = None,
        attach_pdf: bool = True,
    ) -> dict[str, Any]:
        """
        Send quote via email (two-phase).

        The locked phase (shared DocumentSendMixin._prepare_and_mark_sent)
        re-reads the row FOR UPDATE, validates, transitions DRAFT -> SENT and
        commits — releasing the lock. The SES dispatch below then runs with
        no lock held, so a slow or failing email call can no longer hold a
        write lock on the quote or pin a pool connection behind network I/O.
        """
        recipient, _subject, _body, sent_at, outbox_id = self._prepare_and_mark_sent(
            quote_id, to_email, subject, body, attach_pdf=attach_pdf
        )

        # Best-effort immediate delivery, *outside* the row lock; failures
        # stay queued for the outbox drainer (mirrors send_invoice).
        from app.common.email_outbox import EmailOutboxService

        delivered = EmailOutboxService(self._db).deliver_now(outbox_id)

        logger.info(
            "Sent quote: %s",
            quote_id,
            extra={
                "quote_id": str(quote_id),
                "recipient": recipient,
                "attached_pdf": attach_pdf,
                "delivered": delivered,
            },
        )
        return {
            "quote_id": quote_id,
            "sent_to": recipient,
            "sent_at": sent_at,
            "message": (
                "Quote sent successfully"
                if delivered
                else "Quote queued for delivery; the first attempt failed "
                "and will be retried automatically"
            ),
        }

    def approve_quote(
        self,
        quote_id: uuid.UUID,
        approved_at: datetime | None = None,
        approved_by: uuid.UUID | None = None,
    ) -> Quote:
        """Approve a quote. Transitions: DRAFT/SENT → APPROVED.

        Locked load: serializes with mark_as_sent / send_quote /
        convert_to_invoice so a concurrent transition cannot race the
        eligibility checks below (race-condition contract: all status
        transitions load FOR UPDATE). ``is_expired`` reads only column
        attributes (status, due_date), so it needs nothing off the
        relationships suppressed by the bare lazyload("*") row.
        """
        quote = self._get_locked(quote_id)
        self._refuse_expired(quote)
        if quote.status not in [QuoteStatus.SENT, QuoteStatus.DRAFT]:
            raise BadRequestException(
                detail=f"Can only approve SENT or DRAFT quotes. Current status: {quote.status}",
                field="status",
            )
        self._assert_billing_profile_synced(quote)
        if quote.status == QuoteStatus.DRAFT:
            self._reprice(quote)
        self._transition(quote, QuoteStatus.APPROVED)  # enforces state machine
        quote.approved_at = approved_at or datetime.now(UTC)
        quote.approved_by = approved_by
        self._capture_owner_snapshot(quote)
        self._db.flush()
        logger.info(
            "Approved quote: %s",
            quote.quote_number,
            extra={
                "quote_id": str(quote.id),
                "approved_by": str(approved_by) if approved_by else None,
            },
        )
        return quote

    def convert_to_invoice(
        self,
        quote_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        """
        Convert a sent or approved quote to a new draft invoice.

        The invoice takes over the lines, discount and reference, and falls
        due on the customer's terms, counted from today. An approved quote can
        be converted at any time; a sent one only until it expires.

        Atomicity: all mutations run inside a single SAVEPOINT so a
        mid-operation failure cannot leave orphan invoices or a half-converted quote.

        Concurrencythe quote is re-read FOR UPDATE before the
        eligibility check, so two concurrent conversions serialize on the row
        lock and the loser observes INVOICED/related_invoice_id and is
        rejected — one APPROVED quote can never yield two invoices.

        invoice number generation is delegated to InvoiceService.
        """
        from app.modules.invoices.service import InvoiceService

        # Lock the bare row; lazyload('*') keeps the FOR UPDATE off the
        # customer outer join (PostgreSQL rejects FOR UPDATE on the nullable
        # side of an outer join — same pattern as send_quote.
        quote = (
            self._db.query(Quote)
            .options(lazyload("*"))
            .filter(Quote.id == quote_id)
            .with_for_update()
            .first()
        )
        if not quote:
            raise NotFoundException(
                detail=f"Quote with ID '{quote_id}' not found", resource="quote"
            )
        self._refuse_expired(quote)
        if quote.related_invoice_id is not None:
            raise BadRequestException(
                detail="This quote has already been converted to an invoice.",
                field="status",
            )
        if not quote.can_convert_to_invoice:
            raise BadRequestException(
                detail="Only sent or approved quotes can be converted to invoices.",
                field="status",
            )

        # Finalize gate: the billing profile may have been edited (and so
        # unsynced) after approval — re-check before posting to accounting.
        self._assert_billing_profile_synced(quote)

        from app.modules.invoices.schemas import InvoiceCreate

        try:
            with self._db.begin_nested():
                invoice_svc = InvoiceService(self._db)

                today = reporting_date()
                payload = InvoiceCreate(
                    transaction_date=today,
                    due_date=self._terms_due_date(
                        quote.customer_id, quote.currency, today
                    ),
                    rfq_number=quote.rfq_rfp_number,
                    **self._copied_values(quote),
                )

                try:
                    invoice = invoice_svc.create(payload, user_id=user_id)
                except BadRequestException as exc:
                    raise BadRequestException(
                        detail=f"Cannot convert quote: {exc.detail}",
                        field=exc.extra.get("field"),
                    ) from exc

                if quote.status == QuoteStatus.SENT:
                    self._transition(quote, QuoteStatus.APPROVED)
                    quote.approved_at = datetime.now(UTC)
                    self._capture_owner_snapshot(quote)

                self._transition(quote, QuoteStatus.INVOICED)
                quote.invoiced_at = datetime.now(UTC)
                quote.related_invoice_id = invoice.id
                self._db.flush()

            logger.info(
                "Converted quote %s → invoice %s",
                quote.quote_number,
                invoice.invoice_number,
                extra={"quote_id": str(quote.id), "invoice_id": str(invoice.id)},
            )
            return {
                "quote_id": quote.id,
                "invoice_id": invoice.id,
                "invoice_number": invoice.invoice_number,
                "message": "Quote converted to invoice successfully",
            }

        except IntegrityError as e:
            logger.exception("Error converting quote %s to invoice", quote_id)
            raise ConflictException("Failed to create invoice from quote") from e
        except SQLAlchemyError as e:
            logger.exception("Database error converting quote %s", quote_id)
            raise DatabaseException("Failed to convert quote to invoice") from e

    def release_invoice(self, invoice_id: uuid.UUID) -> None:
        """The draft invoice made from a quote is being deleted.

        The quote goes back to approved, ready to be converted again.
        """
        quote = (
            self._db.query(Quote)
            .options(lazyload("*"))
            .filter(Quote.related_invoice_id == invoice_id)
            .with_for_update()
            .first()
        )
        if quote is None:
            return
        self._transition(quote, QuoteStatus.APPROVED)
        quote.related_invoice_id = None
        quote.invoiced_at = None
        self._db.flush()

    def duplicate_quote(
        self, quote_id: uuid.UUID, user_id: uuid.UUID | None = None
    ) -> Quote:
        """Copy a quote into a new draft dated today.

        Works in any status, and is the way to quote again after a quote has
        expired. The copy is valid for the organisation's usual period and
        stays with the same Sales Desk deal.
        """
        original = self.get_by_id(quote_id)
        if not original.line_items:
            raise BadRequestException(
                detail="Cannot duplicate a quote without line items.",
                field="line_items",
            )
        today = reporting_date()
        valid_days = document_settings(self._db).quote_valid_days
        return self.create(
            QuoteCreate(
                transaction_date=today,
                due_date=today + timedelta(days=valid_days),
                **self._copied_values(original),
            ),
            user_id=user_id,
            deal_id=original.deal_id,
        )

    def delete_quote(self, quote_id: uuid.UUID) -> None:
        """
        Delete a quote (soft restriction - only DRAFT quotes can be deleted).
        """
        quote = self.get_by_id(quote_id)

        if quote.status != QuoteStatus.DRAFT:
            raise BadRequestException(
                detail=f"Can only delete DRAFT quotes. Current status: {quote.status}",
                field="status",
            )

        try:
            # Capture the before-image while the row is still live; after the
            # DELETE flush the ORM instance is no longer authoritative.
            quote_number = quote.quote_number
            before = {
                "quote_number": quote.quote_number,
                "status": status_value(quote.status),
                "customer_id": str(quote.customer_id),
                "total_due": str(quote.total_due),
            }

            self._release_sales_quote(quote_id)
            self._db.delete(quote)
            self._db.flush()

            # Durable audit trail: a hard delete must leave
            # evidence, committed atomically with the deletion itself.
            record_audit_event(
                self._db,
                actor_id=self._actor_id,
                entity_type="quote",
                entity_id=quote_id,
                action="hard_deleted",
                before=before,
            )

            logger.warning(
                f"Deleted quote: {quote_number}",
                extra={"quote_id": str(quote_id)},
            )

        except SQLAlchemyError as e:
            logger.exception(f"Error deleting quote {quote_id}")
            raise DatabaseException("Failed to delete quote") from e

    # CALCULATIONS & UTILITIES
    # calculate_totals is inherited from BaseDocumentService;
    # only the response class is quote-specific.

    def get_quote_statistics(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """Get quote statistics for dashboard.

        Delegates to QuoteStatisticsRepository.
        """
        return QuoteStatisticsRepository(self._db).statistics(date_from, date_to)

    def _release_sales_quote(self, quote_id: uuid.UUID) -> None:
        """Let the Sales Desk quote this draft was synced from sync again."""
        from app.modules.sales_quotes.service import SalesQuoteService

        SalesQuoteService(self._db, current_user=self._current_user).release(quote_id)

    def next_quote_number(self) -> str:
        """Generate a unique quote number; Sales Desk quotes use the same ones."""
        return self._ref_gen().generate(
            model=Quote,
            column=Quote.quote_number,
            prefix="QTE",
            lock_key="quote_number",
            width=3,
            use_date_scope=True,
        )

    def _generate_quote_reference(self) -> str:
        """Generate a unique quote reference via ReferenceGenerator."""
        return self._ref_gen().generate(
            model=Quote,
            column=Quote.quote_reference,
            prefix=document_settings(self._db).reference_prefix("quote"),
            lock_key="quote_reference_gen",
            width=4,
            use_date_scope=False,
        )

    # PDF GENERATION

    def _render_pdf(self, quote: Quote) -> bytes:
        """Render a PDF for an already-loaded quote.

        Orchestration (owner branding + ReportLab generator) is shared with
        invoices via DocumentPdfRenderer.
        """
        from app.common.pdf_renderer import DocumentPdfRenderer

        return DocumentPdfRenderer(self._db).render_quote(quote)

    def generate_pdf(self, quote_id: uuid.UUID) -> bytes:
        """Generate PDF for a quote by id."""
        return self._render_pdf(self.get_by_id(quote_id))

    def generate_pdf_for_download(self, quote_id: uuid.UUID) -> tuple[bytes, Quote]:
        """Generate the quote PDF and return it with the loaded quote.

        Loads the quote once and renders from it, so the download endpoint
        does not re-query just for the attachment filename (mirrors
        InvoiceService.generate_pdf_for_download).
        """
        quote = self.get_by_id(quote_id)
        return self._render_pdf(quote), quote
