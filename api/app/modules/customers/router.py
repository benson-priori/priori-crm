"""
Customer API endpoints.
"""

import logging
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from fastapi.responses import StreamingResponse

from app.common.analytics import emit_event
from app.common.currencies import CurrencyCode
from app.common.dependencies import CurrentUser, CustomerServiceDep
from app.common.document_email import (
    DocumentEmailDraft,
    DocumentSendRequest,
    DocumentSendResponse,
)
from app.common.downloads import (
    XLSX_MEDIA_TYPE,
    file_download,
    pdf_download,
    safe_filename_token,
)
from app.common.exceptions import (
    DatabaseException,
    ForbiddenException,
    NotFoundException,
)
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.common.statement_api import (
    PeriodEndParam,
    PeriodStartParam,
    StatementCurrencyParam,
    StatementRangeParam,
)
from app.constants.enums import UserRole
from app.modules.customers.schemas import (
    BillingProfileCreate,
    BillingProfileResponse,
    BillingProfileUpdate,
    CustomerCreate,
    CustomerDeleteCheckResponse,
    CustomerDeleteResponse,
    CustomerDetailResponse,
    CustomerListItem,
    CustomerResponse,
    CustomerStatement,
    CustomerStatusCounts,
    CustomerUpdate,
    FinancialSummary,
)
from app.modules.invoices.schemas import CustomerPayment

logger = logging.getLogger(__name__)

router = APIRouter(route_class=CommitOnSuccessRoute)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a new customer",
    description="Create a new customer record with validation.",
    responses={
        201: {"description": "Customer created successfully"},
        400: {"description": "Invalid request data"},
        409: {"description": "Customer with this name or email already exists"},
    },
)
def create_customer(
    body: CustomerCreate,
    service: CustomerServiceDep,
) -> CustomerResponse:
    """Create a new customer."""
    customer = service.create(body)
    return CustomerResponse.model_validate(customer)


@router.get(
    "",
    summary="List customers",
    description="Get a paginated list of customers with optional filtering and search.",
    responses={
        200: {"description": "List of customers"},
        400: {"description": "Invalid query parameters"},
    },
)
def list_customers(
    service: CustomerServiceDep,
    page: Annotated[int, Query(ge=1, description="Page number (1-indexed)")] = 1,
    per_page: Annotated[int, Query(ge=1, le=100, description="Items per page")] = 10,
    status: Annotated[
        str | None,
        Query(
            description=(
                "Filter: all, active, inactive, deleted, owing (unpaid "
                "balance) or overdue (an overdue invoice)"
            )
        ),
    ] = None,
    search: Annotated[
        str | None,
        Query(description="Search in name, company name, email, code or phone"),
    ] = None,
    with_total: Annotated[
        bool,
        Query(
            alias="withTotal",
            description="Include total/total_pages (runs a COUNT(*); off by default)",
        ),
    ] = False,
    unsynced: Annotated[
        bool,
        Query(
            description=(
                "Only customers with at least one billing profile not yet "
                "pushed to accounting"
            ),
        ),
    ] = False,
) -> PaginatedResponse[CustomerListItem]:
    """List customers with pagination, status filter, and search."""
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    return service.list_customers(
        params, status=status, search=search, unsynced=unsynced
    )


@router.get(
    "/counts",
    summary="Get customer status counts",
    description="Get the count of customers grouped by status for dashboard displays.",
    responses={
        200: {"description": "Customer counts by status"},
    },
)
def get_customer_counts(service: CustomerServiceDep) -> CustomerStatusCounts:
    """Get customer counts by status for filter tabs."""
    return service.get_status_counts()


@router.get(
    "/{customer_id}",
    summary="Get customer details",
    description="Retrieve detailed information for a specific customer including invoices and statements.",
    responses={
        200: {"description": "Customer details"},
        404: {"description": "Customer not found"},
    },
)
def get_customer(
    customer_id: UUID,
    service: CustomerServiceDep,
) -> CustomerDetailResponse:
    """Get a single customer by ID with real invoices and statement."""
    customer = service.get_by_id(customer_id)
    financial = service.get_financial_summaries(customer)

    # Fetch recent invoices (first page, 5 items)
    recent_invoices_page = service.get_invoices(
        customer_id,
        PaginationParams(page=1, per_page=5),
    )
    recent_invoices = [
        {
            "id": str(inv.id),
            "invoice_number": inv.invoice_number,
            "invoice_reference": inv.invoice_reference,
            "amount": float(inv.total_due),
            "balance": float(inv.balance_due),
            "currency": inv.currency,
            "status": inv.status,
            "date": inv.transaction_date.strftime("%d %b %Y"),
        }
        for inv in recent_invoices_page.items
    ]

    # Generate current-year statement
    today = reporting_date()
    try:
        statement = service.generate_statement(
            customer_id,
            period_start=date(today.year, 1, 1),
            period_end=today,
        )
    except (NotFoundException, DatabaseException):
        # Only tolerate expected, narrow failures here so the detail view
        # still renders without a statement. Unexpected errors must
        # propagate to the global exception handlers.
        logger.exception("Failed to generate statement for customer %s", customer_id)
        statement = None

    return CustomerDetailResponse(
        customer=CustomerResponse.model_validate(customer),
        financial_summaries=financial,
        recent_invoices=recent_invoices,
        statement=statement,
    )


@router.put(
    "/{customer_id}",
    summary="Update customer",
    description="Update an existing customer's information.",
    responses={
        200: {"description": "Customer updated successfully"},
        404: {"description": "Customer not found"},
        409: {"description": "Name or email already in use by another customer"},
    },
)
def update_customer(
    customer_id: UUID,
    body: CustomerUpdate,
    service: CustomerServiceDep,
    expected_version: Annotated[
        int,
        Query(
            alias="expectedVersion",
            description=(
                "Pass the version from your last GET response. "
                "If the customer has been modified since, a 409 is returned."
            ),
        ),
    ],
) -> CustomerResponse:
    """Update an existing customer with optimistic locking."""
    customer = service.update(customer_id, body, expected_version)
    return CustomerResponse.model_validate(customer)


@router.post(
    "/{customer_id}/profiles",
    status_code=status.HTTP_201_CREATED,
    summary="Add a billing profile",
    description=(
        "Let the customer be billed in one more of the currencies the "
        "organisation uses. What is left out comes from the billing settings."
    ),
    responses={
        400: {"description": "The organisation does not use this currency"},
        404: {"description": "Customer not found"},
        409: {"description": "The customer already has a profile in this currency"},
    },
)
def add_billing_profile(
    customer_id: UUID, body: BillingProfileCreate, service: CustomerServiceDep
) -> BillingProfileResponse:
    """Add a billing profile in another currency."""
    profile = service.add_profile(customer_id, body)
    return BillingProfileResponse.model_validate(profile)


@router.patch(
    "/{customer_id}/profiles/{currency}",
    summary="Edit a billing profile",
    description=(
        "Update payment terms, tax treatment or credit limit of one "
        "per-currency billing profile. Any accepted change marks the "
        "profile out of sync until it is pushed to accounting again."
    ),
    responses={
        200: {"description": "Billing profile updated (now unsynced)"},
        404: {"description": "Customer or billing profile not found"},
        409: {"description": "Profile modified by another user (stale version)"},
    },
)
def update_billing_profile(
    customer_id: UUID,
    currency: CurrencyCode,
    body: BillingProfileUpdate,
    service: CustomerServiceDep,
    expected_version: Annotated[
        int,
        Query(
            alias="expectedVersion",
            description=(
                "Pass the profile version from your last GET response. "
                "If the profile has been modified since, a 409 is returned."
            ),
        ),
    ],
) -> BillingProfileResponse:
    """Edit a billing profile with optimistic locking; resets its sync flag."""
    profile = service.update_profile(customer_id, currency, body, expected_version)
    return BillingProfileResponse.model_validate(profile)


@router.post(
    "/{customer_id}/profiles/{currency}/sync",
    status_code=status.HTTP_200_OK,
    summary="Mark a billing profile as posted to accounting",
    description=(
        "Flip one per-currency billing profile to synced and stamp "
        "synced_at. Idempotent: re-syncing an already-synced profile "
        "refreshes the timestamp."
    ),
    responses={
        200: {"description": "Billing profile marked synced"},
        404: {"description": "Customer or billing profile not found"},
    },
)
def sync_billing_profile(
    customer_id: UUID,
    currency: CurrencyCode,
    service: CustomerServiceDep,
) -> BillingProfileResponse:
    """Mark one billing profile as pushed to accounting."""
    profile = service.sync_profile(customer_id, currency)
    return BillingProfileResponse.model_validate(profile)


@router.post(
    "/{customer_id}/profiles/sync-all",
    status_code=status.HTTP_200_OK,
    summary="Mark all billing profiles as posted to accounting",
    description="Flip every billing profile of the customer to synced.",
    responses={
        200: {"description": "All billing profiles marked synced"},
        404: {"description": "Customer or billing profiles not found"},
    },
)
def sync_all_billing_profiles(
    customer_id: UUID,
    service: CustomerServiceDep,
) -> list[BillingProfileResponse]:
    """Mark every billing profile of a customer as pushed to accounting."""
    profiles = service.sync_all_profiles(customer_id)
    return [BillingProfileResponse.model_validate(p) for p in profiles]


@router.post(
    "/{customer_id}/activate",
    status_code=status.HTTP_200_OK,
    summary="Activate customer account",
    description="Change customer status from inactive to active.",
    responses={
        200: {"description": "Customer activated successfully"},
        400: {"description": "Customer cannot be activated (e.g., already deleted)"},
        404: {"description": "Customer not found"},
    },
)
def activate_customer(
    customer_id: UUID,
    service: CustomerServiceDep,
) -> CustomerResponse:
    """Activate a customer account."""
    customer = service.activate(customer_id)
    return CustomerResponse.model_validate(customer)


@router.post(
    "/{customer_id}/deactivate",
    status_code=status.HTTP_200_OK,
    summary="Deactivate customer account",
    description="Change customer status from active to inactive.",
    responses={
        200: {"description": "Customer deactivated successfully"},
        400: {
            "description": "Cannot deactivate: customer has outstanding balance or open transactions"
        },
        404: {"description": "Customer not found"},
    },
)
def deactivate_customer(
    customer_id: UUID,
    service: CustomerServiceDep,
    force: Annotated[
        bool,
        Query(description="Skip validation checks for outstanding balance/quotes"),
    ] = False,
) -> CustomerResponse:
    """Deactivate a customer account."""
    customer = service.deactivate(customer_id, force=force)
    return CustomerResponse.model_validate(customer)


@router.get(
    "/{customer_id}/delete-check",
    summary="Pre-delete validation check",
    description="Check what will happen if this customer is deleted.",
    responses={
        200: {"description": "Delete eligibility information retrieved"},
        404: {"description": "Customer not found"},
    },
)
def check_customer_delete_eligibility(
    customer_id: UUID,
    service: CustomerServiceDep,
) -> CustomerDeleteCheckResponse:
    """Check if customer can be deleted and preview consequences."""
    result = service.check_delete_eligibility(customer_id)

    return CustomerDeleteCheckResponse(
        can_delete=result["can_delete"],
        can_hard_delete=result["can_hard_delete"],
        delete_type=result["delete_type"],
        warnings=result["warnings"],
        associated_records=result["associated_records"],
        message=result["message"],
    )


@router.delete(
    "/{customer_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete customer",
    description="Soft delete (default) or permanently remove customer record.",
    responses={
        200: {"description": "Customer deleted successfully"},
        400: {"description": "Cannot delete: customer has associated records"},
        404: {"description": "Customer not found"},
    },
)
def delete_customer(
    customer_id: UUID,
    service: CustomerServiceDep,
    current_user: CurrentUser,
    hard_delete: Annotated[
        bool,
        Query(description="Permanently delete record (default: False = soft delete)"),
    ] = False,
    force: Annotated[
        bool,
        Query(description="Skip safety checks (DANGEROUS - use only for test data)"),
    ] = False,
) -> CustomerDeleteResponse:
    """Delete a customer (soft delete by default)."""
    # Destructive hard-delete is restricted to privileged roles.
    if hard_delete and not UserRole(current_user.role).is_privileged:
        raise ForbiddenException(
            detail="You do not have permission to permanently delete customers.",
            required_permission="admin/manager",
        )
    result = service.delete(customer_id, hard_delete=hard_delete, force=force)

    return CustomerDeleteResponse(
        customer_id=result["customer_id"],
        delete_type=result["delete_type"],
        deleted_at=result["deleted_at"],
        warnings=result.get("warnings", []),
        associated_records=result.get("associated_records", {}),
    )


@router.get(
    "/{customer_id}/financial-summary",
    summary="Get customer financial summary",
    description=(
        "What the customer was invoiced, paid and owes, one entry per currency. "
        "Their own currency comes first and is always there."
    ),
)
def get_customer_financial_summary(
    customer_id: UUID,
    service: CustomerServiceDep,
) -> list[FinancialSummary]:
    """Get financial summary for customer overview."""
    return service.get_financial_summaries(service.get_by_id(customer_id))


@router.get(
    "/{customer_id}/invoices",
    summary="Get customer invoices",
    description="Get paginated list of invoices for a specific customer.",
)
def get_customer_invoices(
    customer_id: UUID,
    service: CustomerServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 10,
    status: Annotated[str | None, Query()] = None,
) -> PaginatedResponse:
    """Get customer's invoice history with pagination and filtering."""
    params = PaginationParams(page=page, per_page=per_page)
    return service.get_invoices(customer_id, params, status_filter=status)


@router.get(
    "/{customer_id}/payments",
    summary="Get customer payments",
    description="Payments received on the customer's invoices, newest first.",
    responses={404: {"description": "Customer not found"}},
)
def get_customer_payments(
    customer_id: UUID,
    service: CustomerServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 10,
    with_total: Annotated[
        bool,
        Query(alias="withTotal", description="Include total/total_pages"),
    ] = False,
) -> PaginatedResponse[CustomerPayment]:
    """Get a customer's payment history."""
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    payments: PaginatedResponse[CustomerPayment] = service.get_payments(
        customer_id, params
    )
    return payments


@router.get(
    "/{customer_id}/statement",
    summary="Generate customer statement",
    description=(
        "Statement of account for a period (the last 12 months by default), with "
        "a section for each currency or for one only: every invoice and payment with a running "
        "balance, the invoices still unpaid on the last day, their ageing, and "
        "whether the two agree."
    ),
    responses={404: {"description": "Customer not found"}},
)
def generate_customer_statement(
    customer_id: UUID,
    service: CustomerServiceDep,
    period_start: PeriodStartParam = None,
    period_end: PeriodEndParam = None,
    range_preset: StatementRangeParam = None,
    currency: StatementCurrencyParam = None,
) -> CustomerStatement:
    """Generate a statement of accounts."""
    statement: CustomerStatement = service.generate_statement(
        customer_id, period_start, period_end, range_preset, currency
    )
    return statement


@router.get(
    "/{customer_id}/statement/pdf",
    summary="Download customer statement as PDF",
    description=(
        "The statement as an A4 document with the organisation's current "
        "branding and payment details. Same parameters as the "
        "statement; the file is named after the statement number."
    ),
    responses={
        200: {"description": "PDF file", "content": {"application/pdf": {}}},
        404: {"description": "Customer not found"},
        500: {"description": "PDF could not be generated"},
    },
)
async def download_customer_statement_pdf(
    customer_id: UUID,
    service: CustomerServiceDep,
    period_start: PeriodStartParam = None,
    period_end: PeriodEndParam = None,
    range_preset: StatementRangeParam = None,
    currency: StatementCurrencyParam = None,
) -> StreamingResponse:
    from app.common.export_limiter import run_export

    # Cap concurrent builds and run the queries and the blocking render in a
    # worker thread. The statement comes back too, for the file name.
    pdf_data, statement = await run_export(
        service.generate_statement_pdf,
        customer_id,
        period_start,
        period_end,
        range_preset,
        currency,
    )
    emit_event(
        "customer_statement_pdf_downloaded",
        {"customer_id": str(customer_id), "row_count": statement.row_count},
    )
    return pdf_download(pdf_data, statement.statement_number)


@router.get(
    "/{customer_id}/statement/email-draft",
    response_model=DocumentEmailDraft,
    summary="The statement email that would be sent, to check first",
    responses={404: {"description": "Customer not found"}},
)
def get_customer_statement_email_draft(
    customer_id: UUID,
    service: CustomerServiceDep,
    period_start: PeriodStartParam = None,
    period_end: PeriodEndParam = None,
    range_preset: StatementRangeParam = None,
    currency: StatementCurrencyParam = None,
) -> DocumentEmailDraft:
    return service.statement_email_draft(
        customer_id, period_start, period_end, range_preset, currency
    )


@router.post(
    "/{customer_id}/statement/send",
    response_model=DocumentSendResponse,
    summary="Email the statement to the customer",
    description=(
        "Sends the statement as a PDF, for the same parameters as the "
        "statement. A failed first attempt is retried automatically, and "
        "repeating the same email within a minute sends nothing."
    ),
    responses={
        400: {"description": "No email address, or not a valid one"},
        404: {"description": "Customer not found"},
        429: {"description": "Too many emails in the last hour"},
    },
)
def send_customer_statement(
    customer_id: UUID,
    service: CustomerServiceDep,
    body: DocumentSendRequest | None = None,
    period_start: PeriodStartParam = None,
    period_end: PeriodEndParam = None,
    range_preset: StatementRangeParam = None,
    currency: StatementCurrencyParam = None,
) -> DocumentSendResponse:
    sent = service.send_statement(
        customer_id,
        body or DocumentSendRequest(),
        period_start,
        period_end,
        range_preset,
        currency,
    )
    return DocumentSendResponse(**sent.result("Statement"))


@router.get(
    "/{customer_id}/statement/excel",
    summary="Export customer statement to Excel",
    description=(
        "The statement as an .xlsx workbook: summary, account activity, unpaid "
        "invoices and ageing. Same parameters as the statement."
    ),
    responses={
        200: {
            "description": "Excel file",
            "content": {XLSX_MEDIA_TYPE: {}},
        },
        404: {"description": "Customer not found"},
    },
)
async def export_customer_statement_excel(
    customer_id: UUID,
    service: CustomerServiceDep,
    period_start: PeriodStartParam = None,
    period_end: PeriodEndParam = None,
    range_preset: StatementRangeParam = None,
    currency: StatementCurrencyParam = None,
) -> StreamingResponse:
    from app.common.export_limiter import run_export

    xlsx_bytes, statement = await run_export(
        service.generate_statement_excel,
        customer_id,
        period_start,
        period_end,
        range_preset,
        currency,
    )
    emit_event(
        "customer_statement_excel_exported",
        {"customer_id": str(customer_id), "row_count": statement.row_count},
    )
    account = safe_filename_token(statement.customer.customer_code or "", "customer")
    if currency:
        account += f"_{currency}"
    return file_download(
        xlsx_bytes,
        f"Statement_{account}_{statement.period_start}_to_{statement.period_end}.xlsx",
        XLSX_MEDIA_TYPE,
    )
