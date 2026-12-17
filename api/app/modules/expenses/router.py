"""
Expense API endpoints — Purchases module.
"""

import logging
import secrets
from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse

from app.common import tenancy
from app.common.dependencies import (
    ExpenseServiceDep,
    require_privileged,
    verify_internal_secret,
)
from app.common.document_filters import STATUSES_HELP, CurrencyFilter
from app.common.downloads import PDF_MEDIA_TYPE, pdf_download
from app.common.exchange_rate import ExchangeRateUpdate
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.common.uploads import MAX_EXPENSE_FILE_BYTES, validate_upload
from app.common.voiding import PaymentState, PaymentVoid
from app.constants.enums import (
    DiscountType,
    DocumentSource,
    ExpenseStatus,
    PaymentMethod,
    PurchaseCategory,
)
from app.lib.storage import storage_service
from app.modules.expenses.schemas import (
    ExpenseCalculationResponse,
    ExpenseCreate,
    ExpenseDocumentResponse,
    ExpenseFilterParams,
    ExpenseLineItemCreate,
    ExpensePaymentCreate,
    ExpensePaymentResponse,
    ExpenseResponse,
    ExpenseSpending,
    ExpenseStatisticsResponse,
    ExpenseStatusCounts,
    ExpenseSummary,
    ExpenseTotals,
    ExpenseUpdate,
    MarkAsPaidRequest,
    VendorPayment,
    VendorPaymentFilterParams,
)
from app.modules.expenses.service import ExpenseService
from app.modules.invoices.schemas import PaymentTotal

logger = logging.getLogger(__name__)

router = APIRouter(route_class=CommitOnSuccessRoute)


# CREATE


@router.post(
    "",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new expense",
    description=(
        "Create a new expense record linked to a vendor. "
        "Calculates subtotal, discount, tax and total from the line items. "
        "Send `payment` when it is already paid in full: that also records a "
        "vendor payment and needs the admin or manager role."
    ),
    responses={
        201: {"description": "Expense created successfully"},
        400: {"description": "Validation error or no line items supplied"},
        403: {"description": "Insufficient role to record the payment"},
        404: {"description": "Vendor not found"},
        409: {"description": "Reference number collision (auto-retried)"},
    },
)
def create_expense(
    body: ExpenseCreate,
    service: ExpenseServiceDep,
) -> ExpenseResponse:
    expense = service.create(body, user_id=service.actor_id)
    return ExpenseResponse.model_validate(expense)


# LIST & AGGREGATES   (fixed paths before /{expense_id})


def expense_filters(
    statuses: Annotated[
        list[ExpenseStatus] | None, Query(description=STATUSES_HELP)
    ] = None,
    status: Annotated[
        ExpenseStatus | None, Query(description="Filter by status")
    ] = None,
    currency: CurrencyFilter = None,
    vendor_id: Annotated[
        UUID | None, Query(alias="vendorId", description="Filter by vendor ID")
    ] = None,
    category: Annotated[PurchaseCategory | None, Query()] = None,
    purchase_order_id: Annotated[
        UUID | None,
        Query(alias="purchaseOrderId", description="Expenses billing this order"),
    ] = None,
    date_from: Annotated[
        date | None, Query(alias="dateFrom", description="Dated on or after this")
    ] = None,
    date_to: Annotated[
        date | None, Query(alias="dateTo", description="Dated on or before this")
    ] = None,
    due_date_from: Annotated[
        date | None, Query(alias="dueDateFrom", description="Due on or after this")
    ] = None,
    due_date_to: Annotated[
        date | None, Query(alias="dueDateTo", description="Due on or before this")
    ] = None,
    is_recurring: Annotated[
        bool | None,
        Query(alias="isRecurring", description="Filter by recurring flag"),
    ] = None,
    search: Annotated[
        str | None,
        Query(
            max_length=100,
            description=(
                "Search number, reference, description, vendor or vendor invoice number"
            ),
        ),
    ] = None,
    as_of: Annotated[
        date | None,
        Query(alias="asOf", description="Work out status and balance on this date"),
    ] = None,
) -> ExpenseFilterParams:
    """What the expense list, its counts, totals and export are narrowed by."""
    return ExpenseFilterParams(
        status=status,
        statuses=statuses,
        currency=currency,
        vendor_id=vendor_id,
        category=category,
        purchase_order_id=purchase_order_id,
        date_from=date_from,
        date_to=date_to,
        due_date_from=due_date_from,
        due_date_to=due_date_to,
        is_recurring=is_recurring,
        search=search,
        as_of=as_of,
    )


ExpenseFilters = Annotated[ExpenseFilterParams, Depends(expense_filters)]


@router.get(
    "",
    response_model=PaginatedResponse[ExpenseSummary],
    summary="List expenses",
    description="Paginated, filterable list of expense records.",
    responses={
        200: {"description": "Paginated expense list"},
    },
)
def list_expenses(
    service: ExpenseServiceDep,
    filters: ExpenseFilters,
    page: Annotated[int, Query(ge=1, description="Page number (1-indexed)")] = 1,
    per_page: Annotated[int, Query(ge=1, le=100, description="Items per page")] = 10,
    with_total: Annotated[
        bool,
        Query(
            alias="withTotal",
            description="Include total/total_pages (runs a COUNT(*); off by default)",
        ),
    ] = False,
) -> PaginatedResponse[ExpenseSummary]:
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    return service.list_expenses(params, filters)


@router.get(
    "/counts",
    response_model=ExpenseStatusCounts,
    summary="Get expense status counts",
    description=(
        "Status counts for the filter-tab bar, within the list's other filters. "
        "Every expense counts once, under the status it shows on the date asked."
    ),
    responses={
        200: {"description": "Counts by status"},
    },
)
def get_expense_counts(
    service: ExpenseServiceDep, filters: ExpenseFilters
) -> ExpenseStatusCounts:
    return service.get_status_counts(filters)


@router.get(
    "/totals",
    summary="What is owed on expenses",
    description=(
        "What is unpaid, overdue and in credit on the expenses in the list, for "
        "each currency on its own."
    ),
)
def get_expense_totals(
    service: ExpenseServiceDep, filters: ExpenseFilters
) -> list[ExpenseTotals]:
    return service.get_totals(filters)


@router.get(
    "/spending",
    summary="What was spent",
    description=(
        "What the expenses in the list come to and what is paid of it, for each "
        "currency on its own. For managers and admins."
    ),
    responses={403: {"description": "Insufficient role"}},
    dependencies=[Depends(require_privileged())],
)
def get_expense_spending(
    service: ExpenseServiceDep, filters: ExpenseFilters
) -> list[ExpenseSpending]:
    return service.get_spending(filters)


# PAYMENTS


def payment_filters(
    state: Annotated[
        PaymentState,
        Query(description="Recorded payments (default), voided ones, or all"),
    ] = PaymentState.RECORDED,
    vendor_id: Annotated[UUID | None, Query(alias="vendorId")] = None,
    currency: CurrencyFilter = None,
    method: Annotated[PaymentMethod | None, Query()] = None,
    date_from: Annotated[
        date | None, Query(alias="dateFrom", description="Paid on or after this date")
    ] = None,
    date_to: Annotated[
        date | None, Query(alias="dateTo", description="Paid on or before this date")
    ] = None,
    search: Annotated[
        str | None,
        Query(
            max_length=100,
            description="Search payment number, reference, expense or vendor name",
        ),
    ] = None,
) -> VendorPaymentFilterParams:
    """What the vendor payments and their totals are narrowed by."""
    return VendorPaymentFilterParams(
        state=state,
        vendor_id=vendor_id,
        currency=currency,
        method=method,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )


VendorPaymentFilters = Annotated[VendorPaymentFilterParams, Depends(payment_filters)]


@router.get(
    "/payments",
    summary="List vendor payments",
    description="Payments on every expense, newest first.",
)
def list_vendor_payments(
    service: ExpenseServiceDep,
    filters: VendorPaymentFilters,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 10,
    with_total: Annotated[
        bool, Query(alias="withTotal", description="Include total/total_pages")
    ] = False,
) -> PaginatedResponse[VendorPayment]:
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    return service.list_payments(params, filters)


@router.get(
    "/payments/totals",
    summary="Total vendor payments",
    description=(
        "What the payments in the list add up to, for each currency on its own. "
        "For managers and admins: it is the cash that went out."
    ),
    responses={403: {"description": "Insufficient role"}},
    dependencies=[Depends(require_privileged())],
)
def get_vendor_payment_totals(
    service: ExpenseServiceDep, filters: VendorPaymentFilters
) -> list[PaymentTotal]:
    return service.payment_totals(filters)


@router.get(
    "/stats/summary",
    response_model=ExpenseStatisticsResponse,
    summary="Get expense statistics",
    description=(
        "Aggregated payables statistics for dashboard display. "
        "Defaults to the current calendar month."
    ),
    responses={
        200: {"description": "Expense statistics"},
    },
)
def get_expense_statistics(
    service: ExpenseServiceDep,
    date_from: Annotated[date | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[date | None, Query(alias="dateTo")] = None,
) -> ExpenseStatisticsResponse:
    stats = service.get_statistics(date_from, date_to)
    return ExpenseStatisticsResponse(**stats)


@router.post(
    "/calculate",
    response_model=ExpenseCalculationResponse,
    summary="Preview expense totals",
    description=(
        "Calculate subtotal, tax_total, and total_due from line items "
        "without persisting. Used for real-time frontend recalculation. "
        "Send the discount and VAT settings to include them."
    ),
    responses={
        200: {"description": "Calculated totals"},
        400: {"description": "Invalid line items"},
    },
)
def calculate_expense_totals(
    line_items: list[ExpenseLineItemCreate],
    expense_date: Annotated[
        date,
        Query(alias="expenseDate", description="Expense tax-point date"),
    ],
    discount_percentage: Annotated[
        Decimal | None, Query(alias="discountPercentage", ge=0, le=100)
    ] = None,
    vat_enabled: Annotated[bool, Query(alias="vatEnabled")] = False,
    vat_rate: Annotated[Decimal | None, Query(alias="vatRate", ge=0, le=1)] = None,
) -> ExpenseCalculationResponse:
    totals: ExpenseCalculationResponse = ExpenseService.calculate_totals(
        line_items,
        discount_type=DiscountType.PERCENTAGE if discount_percentage else None,
        discount_percentage=discount_percentage,
        vat_enabled=vat_enabled,
        vat_rate=vat_rate,
        tax_point_date=expense_date,
    )
    return totals


@router.get(
    "/export/excel",
    summary="Export expenses to Excel",
    description=("Export currently-filtered expenses as an .xlsx workbook."),
    responses={
        200: {
            "description": "Excel file",
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            },
        },
    },
)
async def export_expenses_to_excel(
    service: ExpenseServiceDep,
    filters: ExpenseFilters,
    include_line_items: Annotated[
        bool,
        Query(
            alias="includeLineItems",
            description="Include line items in a separate sheet",
        ),
    ] = False,
) -> StreamingResponse:
    import io

    from app.common.excel import ExcelExporter
    from app.common.export_limiter import run_export
    from app.lib.config import settings

    # Batch-load full ORM rows instead of one get_by_id per row.
    # Fetch one row beyond the cap so truncation is detectable.
    rows = service.list_for_export(
        filters,
        include_line_items=include_line_items,
        limit=settings.BATCH_SIZE + 1,
    )
    truncated = len(rows) > settings.BATCH_SIZE
    expenses = rows[: settings.BATCH_SIZE]

    # Cap concurrency and build the workbook off the event loop.
    exporter = ExcelExporter()
    xlsx_bytes = await run_export(
        exporter.export_expenses, expenses, include_line_items, filters.as_of
    )

    filename = f"Expenses_{reporting_date().strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Truncated": "true" if truncated else "false",
            "X-Export-Limit": str(settings.BATCH_SIZE),
        },
    )


@router.get(
    "/number/{expense_number}",
    response_model=ExpenseResponse,
    summary="Get expense by number",
    description="Retrieve an expense by system number (e.g. EXP-20260519-001).",
    responses={
        200: {"description": "Expense details"},
        404: {"description": "Expense not found"},
    },
)
def get_expense_by_number(
    expense_number: str,
    service: ExpenseServiceDep,
) -> ExpenseResponse:
    expense = service.get_by_number(expense_number)
    return ExpenseResponse.model_validate(expense)


# SINGLE RESOURCE  (/{expense_id} — must follow all fixed paths)


@router.get(
    "/{expense_id}",
    response_model=ExpenseResponse,
    summary="Get expense details",
    description=(
        "Retrieve complete expense record including line items, "
        "payments, and documents."
    ),
    responses={
        200: {"description": "Expense details"},
        404: {"description": "Expense not found"},
    },
)
def get_expense(
    expense_id: UUID,
    service: ExpenseServiceDep,
) -> ExpenseResponse:
    expense = service.get_by_id(expense_id)
    return ExpenseResponse.model_validate(expense)


@router.get(
    "/{expense_id}/pdf",
    summary="Download an expense as PDF",
    responses={
        200: {"description": "PDF file", "content": {PDF_MEDIA_TYPE: {}}},
        404: {"description": "Expense not found"},
    },
)
async def download_expense_pdf(
    expense_id: UUID, service: ExpenseServiceDep
) -> StreamingResponse:
    from app.common.export_limiter import run_export

    content, expense = await run_export(service.generate_pdf_for_download, expense_id)
    return pdf_download(content, expense.expense_reference)


@router.put(
    "/{expense_id}",
    response_model=ExpenseResponse,
    summary="Update expense",
    description=(
        "Update an expense record. "
        "Editable while something is owed; paid and cancelled expenses are not. "
        "The currency follows the vendor. One that bills a purchase order keeps "
        "its vendor and items. "
        "Supplying line_items replaces the full set."
    ),
    responses={
        200: {"description": "Expense updated"},
        400: {"description": "Not editable or validation failed"},
        404: {"description": "Expense or vendor not found"},
        409: {"description": "Version conflict — concurrent edit detected"},
    },
)
def update_expense(
    expense_id: UUID,
    body: ExpenseUpdate,
    service: ExpenseServiceDep,
    expected_version: Annotated[
        int,
        Query(
            alias="expectedVersion",
            description=(
                "Pass the version from your last GET response. "
                "If the expense has been modified since, a 409 is returned."
            ),
        ),
    ],
) -> ExpenseResponse:
    expense = service.update(expense_id, body, expected_version)
    return ExpenseResponse.model_validate(expense)


@router.delete(
    "/{expense_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancel expense (older clients)",
    description=(
        "Same as POST /{expense_id}/cancel: the expense is kept and shown as "
        "cancelled. Refused once it has a payment."
    ),
    responses={
        204: {"description": "Expense cancelled"},
        400: {"description": "It has payments or is already cancelled"},
        403: {"description": "Insufficient role to cancel expenses"},
        404: {"description": "Expense not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def delete_expense(
    expense_id: UUID,
    service: ExpenseServiceDep,
    response: Response,
) -> None:
    service.cancel(expense_id)
    response.headers["X-Delete-Type"] = "soft"


# ACTIONS


@router.put(
    "/{expense_id}/exchange-rate",
    response_model=ExpenseResponse,
    summary="Set the exchange rate",
    description=(
        "Set or clear the rate that converts a foreign-currency expense to "
        "shillings in the VAT report. Allowed once it is paid too, because no "
        "amount on the expense changes."
    ),
    responses={
        200: {"description": "Exchange rate saved"},
        400: {"description": "It is in shillings already, or cancelled"},
        403: {"description": "Insufficient role to set exchange rates"},
        404: {"description": "Expense not found"},
        409: {"description": "Version conflict (concurrent edit detected)"},
    },
    dependencies=[Depends(require_privileged())],
)
def set_expense_exchange_rate(
    expense_id: UUID,
    body: ExchangeRateUpdate,
    service: ExpenseServiceDep,
    expected_version: Annotated[int, Query(alias="expectedVersion")],
) -> ExpenseResponse:
    expense = service.set_exchange_rate(
        expense_id, body.exchange_rate, expected_version
    )
    return ExpenseResponse.model_validate(expense)


@router.post(
    "/{expense_id}/cancel",
    response_model=ExpenseResponse,
    summary="Cancel expense",
    description=(
        "Cancel an expense that has no payments. One made by billing a purchase "
        "order gives its quantities back, so the order can be billed again."
    ),
    responses={
        200: {"description": "Expense cancelled"},
        400: {"description": "It has payments or is already cancelled"},
        403: {"description": "Insufficient role to cancel expenses"},
        404: {"description": "Expense not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def cancel_expense(expense_id: UUID, service: ExpenseServiceDep) -> ExpenseResponse:
    return ExpenseResponse.model_validate(service.cancel(expense_id))


@router.post(
    "/{expense_id}/mark-paid",
    response_model=ExpenseResponse,
    summary="Mark expense as paid",
    description=(
        "Quick action: record one vendor payment for everything still owed. "
        "Already paid, it changes nothing."
    ),
    responses={
        200: {"description": "Expense marked as paid"},
        400: {"description": "Expense is cancelled"},
        403: {"description": "Insufficient role to settle expenses"},
        404: {"description": "Expense not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def mark_expense_as_paid(
    expense_id: UUID,
    service: ExpenseServiceDep,
    body: MarkAsPaidRequest | None = None,
) -> ExpenseResponse:
    paid_at = body.paid_at if body else None
    expense = service.mark_as_paid(expense_id, paid_at)
    return ExpenseResponse.model_validate(expense)


@router.post(
    "/{expense_id}/payments",
    response_model=ExpensePaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a payment",
    description=(
        "Record a vendor payment (VP-0001) against an expense. More than the "
        "balance is accepted and shows as credit on the vendor statement. "
        "Send expectedVersion so that one form sent twice counts once."
    ),
    responses={
        201: {"description": "Payment recorded"},
        400: {"description": "Validation failed or expense is cancelled"},
        403: {"description": "Insufficient role to record payments"},
        404: {"description": "Expense not found"},
        409: {"description": "Already recorded, or the expense has changed"},
    },
    dependencies=[Depends(require_privileged())],
)
def record_expense_payment(
    expense_id: UUID,
    body: ExpensePaymentCreate,
    service: ExpenseServiceDep,
    expected_version: Annotated[int | None, Query(alias="expectedVersion")] = None,
) -> ExpensePaymentResponse:
    payment = service.record_payment(
        expense_id,
        body,
        user_id=service.actor_id,
        expected_version=expected_version,
    )
    return ExpensePaymentResponse.model_validate(payment)


@router.post(
    "/{expense_id}/payments/{payment_id}/void",
    response_model=ExpenseResponse,
    summary="Void a vendor payment",
    description=(
        "Take back a payment recorded by mistake. It stays in the history with "
        "the reason, counts nowhere, and the expense is owed again."
    ),
    responses={
        400: {"description": "The payment is already voided"},
        403: {"description": "Insufficient role to void payments"},
        404: {"description": "Expense or payment not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def void_expense_payment(
    expense_id: UUID,
    payment_id: UUID,
    body: PaymentVoid,
    service: ExpenseServiceDep,
) -> ExpenseResponse:
    expense = service.void_payment(expense_id, payment_id, body.reason)
    return ExpenseResponse.model_validate(expense)


@router.post(
    "/{expense_id}/duplicate",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate expense",
    description=(
        "Create a copy of an expense as a new PENDING record. "
        "Line items are copied; payments and documents are not."
    ),
    responses={
        201: {"description": "Expense duplicated"},
        404: {"description": "Original expense not found"},
        409: {"description": "Reference collision after max retries"},
    },
)
def duplicate_expense(
    expense_id: UUID,
    service: ExpenseServiceDep,
) -> ExpenseResponse:
    duplicate = service.duplicate(expense_id, user_id=service.actor_id)
    return ExpenseResponse.model_validate(duplicate)


# DOCUMENT MANAGEMENT


@router.get(
    "/{expense_id}/documents",
    response_model=list[ExpenseDocumentResponse],
    summary="List expense documents",
    description="Retrieve all documents attached to an expense.",
    responses={
        200: {"description": "Document list"},
        404: {"description": "Expense not found"},
    },
)
def list_expense_documents(
    expense_id: UUID,
    service: ExpenseServiceDep,
) -> list[ExpenseDocumentResponse]:
    expense = service.get_by_id(expense_id)
    return [ExpenseDocumentResponse.model_validate(doc) for doc in expense.documents]


@router.post(
    "/{expense_id}/documents",
    response_model=ExpenseDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an attached document",
    description=(
        "Upload a file, 1.5 MB at most. Send paymentId to attach it to one "
        "vendor payment as its proof. source: form | view | payment_modal."
    ),
    responses={
        201: {"description": "Document registered"},
        404: {"description": "Expense not found"},
    },
)
def attach_expense_document(
    expense_id: UUID,
    service: ExpenseServiceDep,
    file: UploadFile = File(...),
    source: DocumentSource = Form(DocumentSource.FORM),
    payment_id: UUID | None = Form(None, alias="paymentId"),
) -> ExpenseDocumentResponse:
    user_id = service.actor_id

    # A payment_modal document is proof-of-payment; attaching it is a
    # financial action, so require a privileged role (enforced by the service).
    # Ordinary form/view receipts remain attachable
    # by any authenticated member. Checked before any storage write.
    if source == DocumentSource.PAYMENT_MODAL or payment_id is not None:
        service.require_privileged_actor("attach payment documents")

    # Confirm the expense exists (and is owned by the authenticated tenant)
    # before touching storage — raises NotFoundException otherwise.
    service.get_by_id(expense_id)

    mime_type = file.content_type or "application/octet-stream"

    # Single source of truth for the upload attack surface:
    # sanitize name → extension → MIME → size → magic-byte content sniff.
    # Rejects e.g. HTML/executables mislabeled as image/png. Leaves the
    # stream rewound to 0, ready to persist.
    safe_basename, _ext, file_size_bytes = validate_upload(
        file.file,
        file.filename or "unnamed_file",
        mime_type,
        max_bytes=MAX_EXPENSE_FILE_BYTES,
    )

    unique_prefix = secrets.token_hex(8)
    filename = f"{unique_prefix}_{safe_basename}"
    directory = tenancy.storage_directory("expenses", expense_id)

    storage_key = storage_service.upload_file(file.file, directory, filename)

    document = service.attach_document(
        expense_id=expense_id,
        filename=safe_basename,  # preserve original display name
        file_size_bytes=file_size_bytes,
        mime_type=mime_type,
        storage_key=storage_key,
        source=source,
        user_id=user_id,
        payment_id=payment_id,
    )
    return ExpenseDocumentResponse.model_validate(document)


@router.get(
    "/{expense_id}/documents/{document_id}/download",
    summary="Download an expense document",
    description=(
        "Stream a document attached to an expense. Requires authentication; "
        "the document must belong to the given expense. The file is served "
        "through a path-confined storage handle — never a raw client-supplied "
        "path — so storage keys cannot be used for arbitrary file reads."
    ),
    responses={
        200: {"description": "Document file stream"},
        401: {"description": "Authentication required"},
        404: {"description": "Document not found on this expense"},
    },
)
def get_expense_document_download(
    expense_id: UUID,
    document_id: UUID,
    service: ExpenseServiceDep,
) -> StreamingResponse:
    # Ownership: get_document is scoped to (expense_id, document_id) and the
    # service itself depends on CurrentUser, so an unauthenticated caller is
    # rejected before this point and UUID enumeration cannot leak other PII.
    document = service.get_document(expense_id, document_id)

    # download_stream serves through a path-confined handle on local storage
    # and straight from get_object on S3 (raises NotFoundException if missing,
    # BadRequestException on traversal) — never a raw client-supplied path.
    file_stream = storage_service.download_stream(document.storage_key)

    return StreamingResponse(
        file_stream,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": (f'attachment; filename="{document.filename}"')
        },
    )


@router.delete(
    "/{expense_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a document",
    description=(
        "Remove a document from an expense. "
        "The storage object is also deleted after the DB record is removed."
    ),
    responses={
        204: {"description": "Document deleted"},
        403: {"description": "Insufficient role to delete documents"},
        404: {"description": "Document not found on this expense"},
    },
    dependencies=[Depends(require_privileged())],
)
def delete_expense_document(
    expense_id: UUID,
    document_id: UUID,
    service: ExpenseServiceDep,
) -> None:
    storage_key = service.delete_document(expense_id, document_id)
    success = storage_service.delete_file(storage_key)

    if success:
        logger.info(
            "Document file deleted from storage",
            extra={"storage_key": storage_key},
        )
    else:
        logger.warning(
            "Failed to delete document file from storage — orphaned file may remain",
            extra={"storage_key": storage_key},
        )


# SCHEDULER  (internal — hidden from public OpenAPI docs)


@router.post(
    "/internal/transition-overdue",
    include_in_schema=False,
    summary="Nightly overdue transition (retired)",
    description=(
        "Does nothing: overdue is worked out from the due date on every read. "
        "Kept so a scheduler that still calls it does not fail."
    ),
    dependencies=[Depends(verify_internal_secret)],
)
def trigger_overdue_transition() -> dict:
    return {
        "transitioned": 0,
        "organisations": {},
        "message": "Overdue is derived; nothing to transition",
    }
