"""
Purchase Order API endpoints — Purchases module.

CRUD (create / get / get-by-number / update / delete), the totals-preview
endpoint, and the list view (list / counts / Excel export), send, PDF,
and per-PO document attachments (upload / list / download / delete).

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
from app.common.analytics import PurchaseOrderEvent, emit_event
from app.common.dependencies import (
    PurchaseOrderServiceDep,
    require_module,
    require_privileged,
)
from app.common.document_email import DocumentEmailDraft
from app.common.document_filters import STATUSES_HELP, CurrencyFilter
from app.common.downloads import pdf_download
from app.common.exceptions import BadRequestException
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.common.uploads import validate_upload
from app.constants.enums import (
    DiscountType,
    DocumentSource,
    DocumentType,
    ModuleKey,
    PurchaseOrderStatus,
)
from app.lib.storage import storage_service
from app.modules.expenses.schemas import ExpenseResponse
from app.modules.purchase_orders.schemas import (
    PurchaseOrderBill,
    PurchaseOrderCalculationResponse,
    PurchaseOrderCreate,
    PurchaseOrderDocumentResponse,
    PurchaseOrderDuplicateResponse,
    PurchaseOrderFilterParams,
    PurchaseOrderLineItemCreate,
    PurchaseOrderReceive,
    PurchaseOrderResponse,
    PurchaseOrderSendRequest,
    PurchaseOrderSendResponse,
    PurchaseOrderStatusCounts,
    PurchaseOrderSummary,
    PurchaseOrderUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter(route_class=CommitOnSuccessRoute)


# CREATE


@router.post(
    "",
    response_model=PurchaseOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new purchase order",
    description=(
        "Create a new purchase order raised against a vendor. Calculates "
        "discount, tax and total from the line items. It starts as a draft."
    ),
    responses={
        201: {"description": "Purchase order created successfully"},
        400: {"description": "Validation error, inactive vendor, or no line items"},
        404: {"description": "Vendor not found"},
        409: {"description": "Reference collision (auto-retried)"},
    },
)
def create_purchase_order(
    body: PurchaseOrderCreate,
    service: PurchaseOrderServiceDep,
) -> PurchaseOrderResponse:
    purchase_order = service.create(body, user_id=service.actor_id)
    # po_saved reflects the form-save outcome (the status the row landed in);
    # po_created is emitted by the service with the richer creation payload.
    emit_event(
        PurchaseOrderEvent.PO_SAVED,
        {"po_id": str(purchase_order.id), "status": str(purchase_order.status)},
    )
    return PurchaseOrderResponse.model_validate(purchase_order)


# LIST & AGGREGATES  (fixed paths must precede /{po_id})


@router.get(
    "",
    response_model=PaginatedResponse[PurchaseOrderSummary],
    summary="List purchase orders",
    description="Paginated, filterable list of purchase orders.",
    responses={
        200: {"description": "Paginated purchase-order list"},
    },
)
def list_purchase_orders(
    service: PurchaseOrderServiceDep,
    statuses: Annotated[
        list[PurchaseOrderStatus] | None, Query(description=STATUSES_HELP)
    ] = None,
    currency: CurrencyFilter = None,
    page: Annotated[int, Query(ge=1, description="Page number (1-indexed)")] = 1,
    per_page: Annotated[int, Query(ge=1, le=100, description="Items per page")] = 10,
    filter_status: Annotated[
        str | None,
        Query(
            alias="status",
            description="draft | pending | approved | sent | partial | received | canceled",
        ),
    ] = None,
    vendor_id: Annotated[
        UUID | None,
        Query(alias="vendorId", description="Filter by vendor ID"),
    ] = None,
    date_from: Annotated[
        date | None,
        Query(alias="dateFrom", description="order_date >= this value"),
    ] = None,
    date_to: Annotated[
        date | None,
        Query(alias="dateTo", description="order_date <= this value"),
    ] = None,
    delivery_date_from: Annotated[
        date | None,
        Query(alias="deliveryDateFrom", description="delivery_date >= this value"),
    ] = None,
    delivery_date_to: Annotated[
        date | None,
        Query(alias="deliveryDateTo", description="delivery_date <= this value"),
    ] = None,
    search: Annotated[
        str | None,
        Query(description="Search number, reference, vendor quote number or vendor"),
    ] = None,
    with_total: Annotated[
        bool,
        Query(
            alias="withTotal",
            description="Include total/total_pages (runs a COUNT(*); off by default)",
        ),
    ] = False,
) -> PaginatedResponse[PurchaseOrderSummary]:
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    filters = PurchaseOrderFilterParams(
        status=filter_status,
        statuses=statuses,
        currency=currency,
        vendor_id=vendor_id,
        date_from=date_from,
        date_to=date_to,
        delivery_date_from=delivery_date_from,
        delivery_date_to=delivery_date_to,
        search=search,
    )
    return service.list_purchase_orders(params, filters)


@router.get(
    "/counts",
    response_model=PurchaseOrderStatusCounts,
    summary="Get purchase-order status counts",
    description="Per-status counts for the filter-tab bar badges.",
    responses={
        200: {"description": "Counts by status"},
    },
)
def get_purchase_order_counts(
    service: PurchaseOrderServiceDep,
    currency: CurrencyFilter = None,
) -> PurchaseOrderStatusCounts:
    return service.get_status_counts(currency)


@router.get(
    "/export/excel",
    summary="Export purchase orders to Excel",
    description="Export the currently-filtered purchase orders as an .xlsx workbook.",
    responses={
        200: {
            "description": "Excel file",
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            },
        },
    },
)
async def export_purchase_orders_to_excel(
    service: PurchaseOrderServiceDep,
    statuses: Annotated[
        list[PurchaseOrderStatus] | None, Query(description=STATUSES_HELP)
    ] = None,
    currency: CurrencyFilter = None,
    filter_status: Annotated[str | None, Query(alias="status")] = None,
    vendor_id: Annotated[UUID | None, Query(alias="vendorId")] = None,
    date_from: Annotated[date | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[date | None, Query(alias="dateTo")] = None,
    delivery_date_from: Annotated[date | None, Query(alias="deliveryDateFrom")] = None,
    delivery_date_to: Annotated[date | None, Query(alias="deliveryDateTo")] = None,
    search: Annotated[str | None, Query()] = None,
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

    filters = PurchaseOrderFilterParams(
        status=filter_status,
        statuses=statuses,
        currency=currency,
        vendor_id=vendor_id,
        date_from=date_from,
        date_to=date_to,
        delivery_date_from=delivery_date_from,
        delivery_date_to=delivery_date_to,
        search=search,
    )

    # Batch-load full ORM rows; fetch one beyond the cap so truncation is
    # detectable, then trim to the cap for the workbook.
    rows = service.list_for_export(
        filters,
        limit=settings.BATCH_SIZE + 1,
    )
    truncated = len(rows) > settings.BATCH_SIZE
    purchase_orders = rows[: settings.BATCH_SIZE]

    # Fire-and-forget analytics: the active tab (status filter, "all" when
    # unset) and the number of rows actually exported (post-truncation).
    emit_event(
        PurchaseOrderEvent.PO_LIST_EXPORTED,
        {
            "active_filter_tab": filter_status or "all",
            "row_count": len(purchase_orders),
        },
    )

    # Cap concurrency and build the workbook off the event loop.
    exporter = ExcelExporter()
    xlsx_bytes = await run_export(
        exporter.export_purchase_orders, purchase_orders, include_line_items
    )

    filename = f"PurchaseOrders_{reporting_date().strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Truncated": "true" if truncated else "false",
            "X-Export-Limit": str(settings.BATCH_SIZE),
        },
    )


# FIXED PATHS  (must precede /{po_id})


@router.post(
    "/calculate",
    response_model=PurchaseOrderCalculationResponse,
    summary="Preview purchase-order totals",
    description=(
        "Calculate subtotal, tax_total and total from line items without "
        "persisting. Used for real-time frontend recalculation."
    ),
    responses={
        200: {"description": "Calculated totals"},
        400: {"description": "Invalid line items"},
    },
)
def calculate_purchase_order_totals(
    line_items: list[PurchaseOrderLineItemCreate],
    service: PurchaseOrderServiceDep,
    order_date: Annotated[
        date,
        Query(
            alias="orderDate",
            description="Tax-point date used to validate the selected VAT treatment",
        ),
    ],
    vat_enabled: Annotated[
        bool,
        Query(alias="vatEnabled", description="Enable PO-level VAT on the subtotal"),
    ] = False,
    vat_rate: Annotated[
        Decimal | None,
        Query(
            alias="vatRate",
            ge=0,
            le=1,
            description="VAT rate as a fraction (e.g. 0.16). Required when vatEnabled.",
        ),
    ] = None,
    discount_percentage: Annotated[
        Decimal | None, Query(alias="discountPercentage", ge=0, le=100)
    ] = None,
) -> PurchaseOrderCalculationResponse:
    # Enforce the same validation as the create/update schemas: when VAT is
    # enabled a rate must be supplied. This keeps preview/persist parity for
    # malformed requests.
    if vat_enabled and vat_rate is None:
        from fastapi.exceptions import RequestValidationError

        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("query", "vatRate"),
                    "msg": "Value error, vat_rate is required when vat_enabled is true",
                    "input": None,
                }
            ]
        )

    return service.calculate_totals(
        line_items,
        discount_type=DiscountType.PERCENTAGE if discount_percentage else None,
        discount_percentage=discount_percentage,
        tax_point_date=order_date,
        vat_enabled=vat_enabled,
        vat_rate=vat_rate,
    )


def _response(service: PurchaseOrderServiceDep, po_id: UUID) -> PurchaseOrderResponse:
    """The order as it now stands, with everything the response shows loaded."""
    return PurchaseOrderResponse.model_validate(service.get_by_id(po_id))


#: The version the caller last read; a change since then is refused with a 409.
RequiredVersion = Annotated[int, Query(alias="expectedVersion")]
OptionalVersion = Annotated[int | None, Query(alias="expectedVersion")]

_REFUSALS: dict[int | str, dict] = {
    400: {"description": "Not allowed in the order's current status"},
    403: {"description": "Insufficient role"},
    404: {"description": "Purchase order not found"},
    409: {"description": "The order has changed since it was read"},
}


@router.post(
    "/{po_id}/submit",
    response_model=PurchaseOrderResponse,
    summary="Submit for approval",
    description="Draft to pending approval.",
    responses=_REFUSALS,
)
def submit_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
    expected_version: OptionalVersion = None,
) -> PurchaseOrderResponse:
    service.submit(po_id, expected_version)
    return _response(service, po_id)


@router.post(
    "/{po_id}/approve",
    response_model=PurchaseOrderResponse,
    summary="Approve",
    description=(
        "Pending to approved, by an admin or manager. Approving one's own order "
        "is allowed; who submitted and who approved are both kept."
    ),
    responses=_REFUSALS,
    dependencies=[Depends(require_privileged())],
)
def approve_purchase_order(
    po_id: UUID, service: PurchaseOrderServiceDep, expected_version: RequiredVersion
) -> PurchaseOrderResponse:
    service.approve(po_id, expected_version)
    return _response(service, po_id)


@router.post(
    "/{po_id}/reject",
    response_model=PurchaseOrderResponse,
    summary="Reject",
    description="Pending back to draft, by an admin or manager.",
    responses=_REFUSALS,
    dependencies=[Depends(require_privileged())],
)
def reject_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
    expected_version: OptionalVersion = None,
) -> PurchaseOrderResponse:
    service.reject(po_id, expected_version)
    return _response(service, po_id)


@router.post(
    "/{po_id}/receive",
    response_model=PurchaseOrderResponse,
    summary="Receive items",
    description=(
        "Record what arrived on one day, per line and never more than is still "
        "due. The order then shows as partially received or received."
    ),
    responses=_REFUSALS,
)
def receive_purchase_order(
    po_id: UUID,
    body: PurchaseOrderReceive,
    service: PurchaseOrderServiceDep,
    expected_version: RequiredVersion,
) -> PurchaseOrderResponse:
    service.receive(po_id, body, expected_version)
    return _response(service, po_id)


@router.post(
    "/{po_id}/bill",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Convert to expense",
    description=(
        "Create an expense for everything that can be billed now: what was "
        "received, or the whole order when nothing has been, less what is "
        "already billed. Cancelling that expense makes it billable again."
    ),
    responses=_REFUSALS,
    dependencies=[
        Depends(require_privileged()),
        Depends(require_module(ModuleKey.EXPENSES)),
    ],
)
def bill_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
    expected_version: RequiredVersion,
    body: PurchaseOrderBill | None = None,
) -> ExpenseResponse:
    expense = service.bill(po_id, body or PurchaseOrderBill(), expected_version)
    return ExpenseResponse.model_validate(expense)


@router.post(
    "/{po_id}/cancel",
    response_model=PurchaseOrderResponse,
    summary="Cancel",
    description=(
        "Cancel a pending, approved or sent order on which nothing has been "
        "received or billed. A draft is deleted instead."
    ),
    responses=_REFUSALS,
    dependencies=[Depends(require_privileged())],
)
def cancel_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
    expected_version: OptionalVersion = None,
) -> PurchaseOrderResponse:
    service.cancel(po_id, expected_version)
    return _response(service, po_id)


@router.get(
    "/{po_id}/email-draft",
    response_model=DocumentEmailDraft,
    summary="The email that would be sent, to check first",
    responses={404: {"description": "Purchase order not found"}},
    dependencies=[Depends(require_privileged())],
)
def get_purchase_order_email_draft(
    po_id: UUID, service: PurchaseOrderServiceDep
) -> DocumentEmailDraft:
    return service.email_draft(po_id)


@router.post(
    "/{po_id}/send",
    response_model=PurchaseOrderSendResponse,
    summary="Send purchase order to the vendor by email",
    description=(
        "Email an approved purchase order to its vendor and mark it sent. One "
        "already sent can be sent again. The status change and the queued email are committed "
        "atomically (transactional outbox); SES dispatch then runs outside "
        "the row lock, and a failed first attempt is retried automatically "
        "by the outbox drainer. The recipient defaults to the vendor email "
        "and can be overridden in the request."
    ),
    responses={
        200: {"description": "Purchase order sent (or durably queued)"},
        400: {"description": ("Not approved, or the vendor has no email address")},
        403: {"description": "Insufficient role to send purchase orders"},
        404: {"description": "Purchase order not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def send_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
    body: PurchaseOrderSendRequest | None = None,
) -> PurchaseOrderSendResponse:
    request_data = body or PurchaseOrderSendRequest()
    result = service.send_purchase_order(
        po_id,
        to_email=request_data.to_email,
        subject=request_data.subject,
        body=request_data.body,
        attach_pdf=request_data.attach_pdf,
    )
    return PurchaseOrderSendResponse(**result)


@router.post(
    "/{po_id}/mark-as-sent",
    response_model=PurchaseOrderResponse,
    summary="Mark a purchase order as sent (no email)",
    description=(
        "Approved to sent without an email, for an order handed to the vendor "
        "directly. Already sent, it changes nothing."
    ),
    responses={
        200: {"description": "Purchase order marked as sent"},
        400: {"description": "Not approved"},
        403: {"description": "Insufficient role to mark purchase orders sent"},
        404: {"description": "Purchase order not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def mark_purchase_order_as_sent(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
) -> PurchaseOrderResponse:
    service.mark_as_sent(po_id)
    return _response(service, po_id)


@router.post(
    "/{po_id}/duplicate",
    response_model=PurchaseOrderDuplicateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate purchase order",
    description=(
        "Copy a purchase order, whatever its status, into a new draft dated "
        "today and expected in a week. The vendor must be active. Documents and "
        "the vendor's quote number are not copied."
    ),
    responses={
        201: {"description": "Purchase order duplicated successfully"},
        404: {"description": "Purchase order not found"},
    },
)
def duplicate_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
) -> PurchaseOrderDuplicateResponse:
    duplicate = service.duplicate(po_id, service.actor_id)
    return PurchaseOrderDuplicateResponse(
        original_po_id=po_id,
        new_po_id=duplicate.id,
        new_po_reference=duplicate.po_reference,
        message="Purchase order duplicated successfully",
    )


@router.get(
    "/number/{po_number}",
    response_model=PurchaseOrderResponse,
    summary="Get purchase order by number",
    description="Retrieve a purchase order by system number (e.g. PO-20260616-001).",
    responses={
        200: {"description": "Purchase order details"},
        404: {"description": "Purchase order not found"},
    },
)
def get_purchase_order_by_number(
    po_number: str,
    service: PurchaseOrderServiceDep,
) -> PurchaseOrderResponse:
    purchase_order = service.get_by_number(po_number)
    return PurchaseOrderResponse.model_validate(purchase_order)


# SINGLE RESOURCE  (/{po_id} — must follow all fixed paths)


@router.get(
    "/{po_id}",
    response_model=PurchaseOrderResponse,
    summary="Get purchase order details",
    description=(
        "Retrieve a complete purchase order including its vendor and line items."
    ),
    responses={
        200: {"description": "Purchase order details"},
        404: {"description": "Purchase order not found"},
    },
)
def get_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
) -> PurchaseOrderResponse:
    purchase_order = service.get_by_id(po_id)
    emit_event(PurchaseOrderEvent.PO_VIEWED, {"po_id": str(po_id)})
    return PurchaseOrderResponse.model_validate(purchase_order)


@router.put(
    "/{po_id}",
    response_model=PurchaseOrderResponse,
    summary="Update purchase order",
    description=(
        "Edit a draft or pending purchase order. The currency follows the "
        "vendor. Supplying lineItems replaces the full set. Pass "
        "expectedVersion (from your last GET) for optimistic-lock protection."
    ),
    responses={
        200: {"description": "Purchase order updated"},
        400: {"description": "Not editable or validation failed"},
        404: {"description": "Purchase order or vendor not found"},
        409: {"description": "Version conflict — concurrent edit detected"},
    },
)
def update_purchase_order(
    po_id: UUID,
    body: PurchaseOrderUpdate,
    service: PurchaseOrderServiceDep,
    expected_version: Annotated[
        int,
        Query(
            alias="expectedVersion",
            description=(
                "Pass the version from your last GET response. If the purchase "
                "order has been modified since, a 409 is returned."
            ),
        ),
    ],
) -> PurchaseOrderResponse:
    purchase_order = service.update(po_id, body, expected_version)
    emit_event(
        PurchaseOrderEvent.PO_SAVED,
        {"po_id": str(po_id), "status": str(purchase_order.status)},
    )
    return PurchaseOrderResponse.model_validate(purchase_order)


@router.delete(
    "/{po_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete purchase order",
    description=(
        "Delete a draft for good. Anything later is a record: cancel it instead."
    ),
    responses={
        204: {"description": "Purchase order deleted"},
        400: {"description": "Not deletable in the current status"},
        403: {"description": "Insufficient role to delete purchase orders"},
        404: {"description": "Purchase order not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def delete_purchase_order(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
    response: Response,
) -> None:
    service.delete(po_id)
    response.headers["X-Delete-Type"] = "hard"


@router.get(
    "/{po_id}/pdf",
    summary="Download purchase order as PDF",
    description=(
        "Generate and stream the purchase-order PDF. The document is "
        "read-only: no edit controls, action buttons or attachments list. "
        "Available at any status. Owner branding comes from the PO's "
        "immutable snapshot once sent, else the live profile for a Draft "
        "preview."
    ),
    responses={
        200: {"description": "PDF file", "content": {"application/pdf": {}}},
        404: {"description": "Purchase order not found"},
        500: {"description": "PDF could not be generated"},
    },
)
async def download_purchase_order_pdf(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
) -> StreamingResponse:
    from app.common.export_limiter import run_export

    # Cap concurrent PDF builds and run the blocking render in a worker
    # thread. Loads the PO once (no second query just for the filename).
    pdf_data, purchase_order = await run_export(
        service.generate_pdf_for_download, po_id
    )

    emit_event(PurchaseOrderEvent.PO_PDF_DOWNLOADED, {"po_id": str(po_id)})

    return pdf_download(pdf_data, purchase_order.po_reference)


# DOCUMENT MANAGEMENT  (per-PO attachments)


@router.get(
    "/{po_id}/documents",
    response_model=list[PurchaseOrderDocumentResponse],
    summary="List purchase-order documents",
    description="Retrieve all documents attached to a purchase order.",
    responses={
        200: {"description": "Document list"},
        404: {"description": "Purchase order not found"},
    },
)
def list_purchase_order_documents(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
) -> list[PurchaseOrderDocumentResponse]:
    purchase_order = service.get_by_id(po_id)
    return [
        PurchaseOrderDocumentResponse.model_validate(doc)
        for doc in purchase_order.documents
    ]


@router.post(
    "/{po_id}/documents",
    response_model=PurchaseOrderDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document to a purchase order",
    description=(
        "Attach a supporting document to a purchase order. The file is "
        "validated (type allow-list, max size, magic-byte content sniff) and "
        "written to object storage, then its metadata is persisted. "
        "Files can be added at any status. source: 'form' or 'view'. Payment "
        "proofs belong on the expense that bills the order."
    ),
    responses={
        201: {"description": "Document uploaded"},
        400: {"description": "Unsupported type, oversize, or invalid source"},
        404: {"description": "Purchase order not found"},
    },
)
def upload_purchase_order_document(
    po_id: UUID,
    service: PurchaseOrderServiceDep,
    file: UploadFile = File(...),
    source: str = Form("form"),
    document_type: DocumentType = Form(DocumentType.OTHER, alias="documentType"),
) -> PurchaseOrderDocumentResponse:
    user_id = service.actor_id

    # An unknown or payment source is a clear 400, not a database error.
    if source not in (DocumentSource.FORM, DocumentSource.VIEW):
        raise BadRequestException(
            detail="source must be 'form' or 'view'.", field="source"
        )

    # Confirm the PO exists before touching storage — raises NotFoundException
    # otherwise, so we never write an object for a non-existent PO.
    service.get_by_id(po_id)

    mime_type = file.content_type or "application/octet-stream"

    # Single source of truth for the upload attack surface:
    # sanitize name -> extension -> MIME -> size -> magic-byte content sniff.
    # Leaves the stream rewound to 0, ready to persist.
    safe_basename, _ext, file_size_bytes = validate_upload(
        file.file, file.filename or "unnamed_file", mime_type
    )

    unique_prefix = secrets.token_hex(8)
    filename = f"{unique_prefix}_{safe_basename}"
    directory = tenancy.storage_directory("purchase_orders", po_id)

    storage_key = storage_service.upload_file(file.file, directory, filename)

    document = service.attach_document(
        po_id=po_id,
        filename=safe_basename,  # preserve the original display name
        file_size_bytes=file_size_bytes,
        mime_type=mime_type,
        storage_key=storage_key,
        source=DocumentSource(source),
        user_id=user_id,
        document_type=document_type.value,
    )
    return PurchaseOrderDocumentResponse.model_validate(document)


@router.get(
    "/{po_id}/documents/{document_id}/download",
    summary="Download a purchase-order document",
    description=(
        "Stream a document attached to a purchase order. Requires "
        "authentication; the document must belong to the given purchase "
        "order. The file is served through a path-confined storage handle — "
        "never a raw client-supplied path — so storage keys cannot be used "
        "for arbitrary file reads."
    ),
    responses={
        200: {"description": "Document file stream"},
        401: {"description": "Authentication required"},
        404: {"description": "Document not found on this purchase order"},
    },
)
def download_purchase_order_document(
    po_id: UUID,
    document_id: UUID,
    service: PurchaseOrderServiceDep,
) -> StreamingResponse:
    # Ownership: get_document is scoped to (po_id, document_id) and the
    # service depends on CurrentUser, so an unauthenticated caller is rejected
    # before this point and UUID enumeration cannot leak another PO's file.
    document = service.get_document(po_id, document_id)

    emit_event(
        PurchaseOrderEvent.PO_DOCUMENT_DOWNLOADED,
        {"po_id": str(po_id), "document_id": str(document_id)},
    )

    # download_stream serves through a path-confined handle (local) or
    # straight from get_object (S3); never a raw client-supplied path.
    file_stream = storage_service.download_stream(document.storage_key)

    return StreamingResponse(
        file_stream,
        media_type=document.mime_type,
        headers={"Content-Disposition": f'attachment; filename="{document.filename}"'},
    )


@router.delete(
    "/{po_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a purchase-order document",
    description=(
        "Remove a document from a purchase order. The storage object is also "
        "deleted after the DB record is removed."
    ),
    responses={
        204: {"description": "Document deleted"},
        403: {"description": "Insufficient role to delete documents"},
        404: {"description": "Document not found on this purchase order"},
    },
    dependencies=[Depends(require_privileged())],
)
def delete_purchase_order_document(
    po_id: UUID,
    document_id: UUID,
    service: PurchaseOrderServiceDep,
) -> None:
    storage_key = service.delete_document(po_id, document_id)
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
