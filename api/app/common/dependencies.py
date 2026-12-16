"""FastAPI dependencies for database sessions, authentication, and services."""

import secrets
import uuid
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.common import tenancy
from app.common.currencies import CurrencyCode, require_configured
from app.common.database import get_db
from app.common.exceptions import (
    ForbiddenException,
    OrganisationMismatchException,
    OrganisationUnavailableException,
    UnauthorizedException,
)
from app.common.security import bearer_scheme, decode_access_token
from app.constants.enums import (
    ESSENTIAL_MODULES,
    PRIVILEGED_ROLES,
    ModuleKey,
    OwnerStatus,
    UserRole,
)
from app.lib.config import settings

if TYPE_CHECKING:
    from app.modules.companies.service import CompanyService
    from app.modules.deals.service import DealService
    from app.modules.nurture.service import NurtureService
    from app.modules.onboarding.service import OnboardingService
    from app.modules.products.service import ProductService
    from app.modules.sales_desk.service import SalesDeskService
    from app.modules.sales_quotes.service import SalesQuoteService

# Type alias for database session dependency
DbSession = Annotated[Session, Depends(get_db)]

#: Header each tab sends with the organisation it believes it is in.
ORGANISATION_HEADER = "X-Organisation-Id"


async def get_current_user(
    request: Request,
    db: DbSession,
    token: dict = Depends(decode_access_token),
) -> "User":  # noqa: F821
    """Authenticate the request and scope it to the token's organisation.

    The token's ``org`` claim is the only authority for which organisation
    a request acts in (ADR-0015). The person must hold an active membership
    of that organisation, and the organisation must be active; the role
    every check reads is the membership's. A tab that sends a different
    ``X-Organisation-Id`` is refused with 409 so a stale tab cannot write
    into the wrong organisation.

    The platform operator (super admin) works outside every organisation
    (ADR-0011): no organisation is bound, so business tables refuse them.

    Async so the organisation is set in the request's context, where the
    sync dependencies and endpoint that run after it (and code with no
    session, such as PDF formatting) can see it; the database work runs in
    the threadpool.
    """
    user, organisation_id = await run_in_threadpool(_authenticate, request, db, token)
    if organisation_id is not None:
        tenancy.set_request_organisation(organisation_id)
    return user


def _authenticate(
    request: Request, db: Session, token: dict
) -> tuple["User", uuid.UUID | None]:  # noqa: F821
    from app.modules.auth.models import User

    user = db.query(User).filter(User.id == token["sub"]).first()

    if user is None:
        raise UnauthorizedException("User not found")

    if not user.is_active:
        raise UnauthorizedException("User account is inactive")

    request.state.user_id = user.id
    if user.role == UserRole.PLATFORM_OPERATOR.value:
        return user, None

    organisation, membership = resolve_membership(db, user, token.get("org"))
    sent = request.headers.get(ORGANISATION_HEADER)
    if sent and sent.strip().lower() != str(organisation.id):
        raise OrganisationMismatchException()

    tenancy.bind(db, organisation.id)
    # The role every check reads is the one held in this organisation.
    set_committed_value(user, "role", membership.role)
    request.state.organisation_id = organisation.id
    _track_settings_version(request, db, organisation)
    return user, organisation.id


def resolve_membership(db: Session, user, organisation_claim: str | None):
    """The organisation a token acts in, and the person's membership of it.

    A token issued before organisations were plural has no ``org`` claim;
    it is accepted while the person belongs to exactly one organisation and
    re-issued with the claim at the next refresh.
    """
    from app.modules.members.models import OrganisationMembership
    from app.modules.owner.models import OwnerProfile

    query = (
        db.query(OwnerProfile, OrganisationMembership)
        .join(
            OrganisationMembership,
            OrganisationMembership.owner_profile_id == OwnerProfile.id,
        )
        .filter(
            OrganisationMembership.user_id == user.id,
            OrganisationMembership.status == "active",
        )
    )
    if organisation_claim:
        try:
            claimed = uuid.UUID(str(organisation_claim))
        except ValueError as exc:
            raise UnauthorizedException("Invalid or expired token.") from exc
        found = query.filter(OwnerProfile.id == claimed).first()
        if found is None:
            raise OrganisationUnavailableException(
                "You are no longer a member of this organisation."
            )
    else:
        rows = query.all()
        if len(rows) != 1:
            raise UnauthorizedException("Sign in again to choose an organisation.")
        found = rows[0]
    organisation, membership = found
    if organisation.status != OwnerStatus.ACTIVE.value:
        raise OrganisationUnavailableException(
            "This organisation is suspended. Contact your administrator."
        )
    return organisation, membership


def _track_settings_version(request: Request, db: Session, organisation) -> None:
    """Report the organisation's settings version and refresh the cache.

    The version goes back to the client as ``X-Settings-Version`` (so open
    tabs refetch settings when it moves), and refreshes this worker's
    settings cache when another worker saved a change.
    """
    from app.modules.settings import cache

    version = organisation.settings_version
    request.state.settings_version = version or 0
    cache.ensure_current(db, version, organisation.id)


def token_organisation_id(
    db: DbSession,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> uuid.UUID | None:
    """The organisation a valid bearer token acts in, or None.

    For checks that run before (or without) authentication, such as the
    module gate on routers that also host internal-secret endpoints; the
    membership itself is checked by :func:`get_current_user`. A token from
    before organisations were plural has no ``org`` claim: it acts in the
    person's only organisation, as :func:`resolve_membership` decides.
    """
    if credentials is None or not credentials.credentials:
        return None
    try:
        payload = decode_access_token(credentials)
        claim = payload.get("org")
        if claim:
            return uuid.UUID(str(claim))
        from app.modules.members.models import OrganisationMembership

        rows = (
            db.query(OrganisationMembership.owner_profile_id)
            .filter(
                OrganisationMembership.user_id == uuid.UUID(str(payload.get("sub"))),
                OrganisationMembership.status == "active",
            )
            .limit(2)
            .all()
        )
        return rows[0][0] if len(rows) == 1 else None
    except (UnauthorizedException, ValueError):
        return None


# Type alias for current user dependency
CurrentUser = Annotated["User", Depends(get_current_user)]  # noqa: F821


def require_role(*allowed_roles: UserRole):
    """Build a dependency that rejects users whose role is not allowed.

    Use for ad-hoc role sets. For the common destructive/financial gate,
    prefer :func:`require_privileged`, which centralizes the policy.
    """
    allowed = set(allowed_roles)

    def _check(current_user: CurrentUser):
        if UserRole(current_user.role) not in allowed:
            raise ForbiddenException(
                detail="You do not have permission to perform this action.",
                required_permission="/".join(sorted(r.value for r in allowed)),
            )
        return current_user

    return _check


def require_privileged():
    """Dependency gating destructive/financial actions to privileged roles.

    The single place that encodes the ``PRIVILEGED_ROLES`` policy (ADMIN /
    MANAGER). Use on every financial or destructive endpoint, e.g.::

        dependencies=[Depends(require_privileged())]
    """

    def _check(current_user: CurrentUser):
        if not UserRole(current_user.role).is_privileged:
            raise ForbiddenException(
                detail="You do not have permission to perform this action.",
                required_permission="/".join(sorted(r.value for r in PRIVILEGED_ROLES)),
            )
        return current_user

    return _check


def require_module(module_key: ModuleKey):
    """Build a router-wide dependency rejecting requests to a disabled module.

    Per-owner module entitlements: a missing ``owner_module_settings`` row
    means ENABLED (default-on), so the gate only rejects when an explicit
    ``enabled = false`` override exists. Attach at router level::

        app.include_router(
            invoices_router, ..., dependencies=[Depends(require_module(ModuleKey.INVOICES))]
        )

    Deliberately independent of authentication (no ``CurrentUser``): gated
    routers also host internal-secret scheduler endpoints, and module
    availability is org state, not a per-user permission. The organisation
    is the bearer token's; a request with none (the scheduler, which gates
    each organisation itself, or an unauthenticated call the route will
    refuse anyway) passes through. Essential modules are never gated
    (defense in depth — their routers should not attach this at all).
    """

    def _check(
        db: DbSession,
        organisation_id: uuid.UUID | None = Depends(token_organisation_id),
    ) -> None:
        if organisation_id is not None:
            ensure_module_enabled(db, organisation_id, module_key)

    return _check


def ensure_module_enabled(
    db: Session, organisation_id: uuid.UUID, module_key: ModuleKey
) -> None:
    """403 when the module is off. For work that reaches into another module."""
    if not module_enabled(db, organisation_id, module_key):
        raise ForbiddenException(
            detail=(
                f"The '{module_key.value}' module is disabled for this "
                "organisation. Contact an administrator to enable it."
            ),
            required_permission=f"module:{module_key.value}",
        )


def module_enabled(
    db: Session, organisation_id: uuid.UUID, module_key: ModuleKey
) -> bool:
    """Whether a module is on for an organisation (a missing row means on)."""
    if module_key in ESSENTIAL_MODULES:
        return True

    from app.modules.owner.models import OwnerModuleSetting

    row = (
        db.query(OwnerModuleSetting.enabled)
        .filter(
            OwnerModuleSetting.owner_profile_id == organisation_id,
            OwnerModuleSetting.module_key == module_key.value,
        )
        .first()
    )
    return row is None or row.enabled


def report_currency(
    _user: CurrentUser,
    currency: Annotated[
        CurrencyCode | None,
        Query(
            description=(
                "ISO-4217 currency to report in (single-currency); defaults to "
                "the organisation's reporting currency"
            )
        ),
    ] = None,
) -> str:
    """The currency asked for, else the organisation's reporting currency.

    One that is turned off can still be reported in; one never set up cannot.

    Depends on the signed-in user so the organisation is in scope first.
    """
    if currency is not None:
        return require_configured(currency)
    from app.modules.settings import cache

    return cache.current().money.reporting_currency


#: A report's currency: the ``currency`` query, else the organisation's.
ReportCurrency = Annotated[str, Depends(report_currency)]


def verify_internal_secret(
    x_internal_secret: Annotated[str | None, Header(alias="X-Internal-Secret")] = None,
) -> None:
    """Authenticate machine-to-machine / scheduler calls via a shared secret.

    Used to protect internal endpoints (e.g. nightly overdue transition) that
    must never be publicly callable. The header is compared in constant time.
    If no secret is configured the endpoint is refused outright, so a
    misconfigured deployment fails closed rather than open.
    """
    expected = settings.INTERNAL_API_SECRET
    if not expected:
        raise ForbiddenException(
            detail="Internal endpoint is not enabled (no INTERNAL_API_SECRET configured)."
        )
    if not x_internal_secret or not secrets.compare_digest(x_internal_secret, expected):
        raise UnauthorizedException("Invalid or missing internal credentials.")


def get_customer_service(db: DbSession, current_user: CurrentUser):
    """Provide a CustomerService scoped to the current request and acting user."""
    from app.modules.customers.service import CustomerService

    return CustomerService(db, current_user=current_user)


CustomerServiceDep = Annotated["CustomerService", Depends(get_customer_service)]  # noqa: F821


def get_invoice_service(db: DbSession, current_user: CurrentUser):
    """Provide a InvoiceService scoped to the current request and acting user."""
    from app.modules.invoices.service import InvoiceService

    return InvoiceService(db, current_user=current_user)


InvoiceServiceDep = Annotated["InvoiceService", Depends(get_invoice_service)]  # noqa: F821


def get_quote_service(db: DbSession, current_user: CurrentUser):
    """Provide a QuoteService scoped to the current request and acting user."""
    from app.modules.quotes.service import QuoteService

    return QuoteService(db, current_user=current_user)


QuoteServiceDep = Annotated["QuoteService", Depends(get_quote_service)]  # noqa: F821


def get_company_service(db: DbSession, current_user: CurrentUser):
    """Provide a CompanyService scoped to the current request and acting user."""
    from app.modules.companies.service import CompanyService

    return CompanyService(db, current_user=current_user)


CompanyServiceDep = Annotated["CompanyService", Depends(get_company_service)]


def get_deal_service(db: DbSession, current_user: CurrentUser):
    """Provide a DealService scoped to the current request and acting user."""
    from app.modules.deals.service import DealService

    return DealService(db, current_user=current_user)


DealServiceDep = Annotated["DealService", Depends(get_deal_service)]


def get_sales_quote_service(
    db: DbSession, current_user: CurrentUser
) -> "SalesQuoteService":
    """Provide a SalesQuoteService for the current request and acting user."""
    from app.modules.sales_quotes.service import SalesQuoteService

    return SalesQuoteService(db, current_user=current_user)


SalesQuoteServiceDep = Annotated["SalesQuoteService", Depends(get_sales_quote_service)]


def get_nurture_service(db: DbSession, current_user: CurrentUser) -> "NurtureService":
    """Provide a NurtureService scoped to the current request and acting user."""
    from app.modules.nurture.service import NurtureService

    return NurtureService(db, current_user=current_user)


NurtureServiceDep = Annotated["NurtureService", Depends(get_nurture_service)]


def get_onboarding_service(
    db: DbSession, current_user: CurrentUser
) -> "OnboardingService":
    """Provide an OnboardingService scoped to the current request and acting user."""
    from app.modules.onboarding.service import OnboardingService

    return OnboardingService(db, current_user=current_user)


OnboardingServiceDep = Annotated["OnboardingService", Depends(get_onboarding_service)]


def get_expense_service(db: DbSession, current_user: CurrentUser) -> "ExpenseService":  # noqa: F821
    """Provide an ExpenseService scoped to the current request and acting user."""
    from app.modules.expenses.service import ExpenseService

    return ExpenseService(db, current_user=current_user)


ExpenseServiceDep = Annotated["ExpenseService", Depends(get_expense_service)]  # noqa: F821


def get_purchase_order_service(
    db: DbSession, current_user: CurrentUser
) -> "PurchaseOrderService":  # noqa: F821
    """Provide a PurchaseOrderService scoped to the request and acting user."""
    from app.modules.purchase_orders.service import PurchaseOrderService

    return PurchaseOrderService(db, current_user=current_user)


PurchaseOrderServiceDep = Annotated[
    "PurchaseOrderService", Depends(get_purchase_order_service)  # noqa: F821
]


def get_vendor_service(db: DbSession, current_user: CurrentUser):
    """Provide a VendorService scoped to the current request and acting user."""
    from app.modules.vendors.service import VendorService

    return VendorService(db, current_user=current_user)


VendorServiceDep = Annotated["VendorService", Depends(get_vendor_service)]  # noqa: F821


def get_product_service(db: DbSession, current_user: CurrentUser):
    """Provide a ProductService scoped to the current request and acting user."""
    from app.modules.products.service import ProductService

    return ProductService(db, current_user=current_user)


ProductServiceDep = Annotated["ProductService", Depends(get_product_service)]


def get_owner_service(db: DbSession, current_user: CurrentUser):
    """Provide an OwnerService scoped to the current request and acting user."""
    from app.modules.owner.service import OwnerService

    return OwnerService(db, current_user=current_user)


OwnerServiceDep = Annotated["OwnerService", Depends(get_owner_service)]  # noqa: F821


def get_organisations_service(db: DbSession, current_user: CurrentUser):
    """Provide an OrganisationsService acting as the signed-in admin."""
    from app.modules.owner.organisations import OrganisationsService

    return OrganisationsService(db, current_user=current_user)


OrganisationsServiceDep = Annotated[
    "OrganisationsService", Depends(get_organisations_service)  # noqa: F821
]


def get_settings_service(db: DbSession, current_user: CurrentUser):
    """Provide a SettingsService scoped to the current request and acting user."""
    from app.modules.settings.service import SettingsService

    return SettingsService(db, current_user=current_user)


SettingsServiceDep = Annotated[
    "SettingsService", Depends(get_settings_service)  # noqa: F821
]


def get_members_service(db: DbSession, current_user: CurrentUser):
    """Provide a MembersService scoped to the current request and acting user."""
    from app.modules.members.service import MembersService

    return MembersService(db, current_user=current_user)


MembersServiceDep = Annotated[
    "MembersService", Depends(get_members_service)  # noqa: F821
]


def get_platform_service(db: DbSession, current_user: CurrentUser):
    """Provide a PlatformService acting as the signed-in super admin."""
    from app.modules.platform.service import PlatformService

    return PlatformService(db, current_user=current_user)


PlatformServiceDep = Annotated[
    "PlatformService", Depends(get_platform_service)  # noqa: F821
]


def get_dashboard_service(db: DbSession, current_user: CurrentUser):
    """The dashboard, on the same kind of snapshot as the reports."""
    from app.modules.dashboard.service import DashboardService

    _start_report_snapshot(db)
    return DashboardService(db, current_user=current_user)


DashboardServiceDep = Annotated[
    "DashboardService", Depends(get_dashboard_service)  # noqa: F821
]


def _start_report_snapshot(db: Session) -> None:
    """Start a read-only repeatable-read transaction for report queries."""
    if db.in_transaction():
        db.commit()

    bind = db.get_bind()
    if bind.dialect.name == "postgresql":
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        db.execute(text("SET TRANSACTION READ ONLY"))


def get_reports_service(db: DbSession, current_user: CurrentUser):
    """Provide a report service on one consistent PostgreSQL read snapshot.

    Authentication has already read the user with this request session. End
    that short transaction before starting the report transaction so
    ``REPEATABLE READ`` is applied before any report query executes.

    SQLite remains on its normal test fallback; it does not prove PostgreSQL
    snapshot semantics.
    """
    from app.modules.reports.service import ReportsService

    _start_report_snapshot(db)
    return ReportsService(db, current_user=current_user)


ReportsServiceDep = Annotated["ReportsService", Depends(get_reports_service)]  # noqa: F821


def get_statements_service(db: DbSession, current_user: CurrentUser):
    """The income statement and cashflow, on the same kind of snapshot."""
    from app.modules.statements.service import StatementsService

    _start_report_snapshot(db)
    return StatementsService(db, current_user=current_user)


StatementsServiceDep = Annotated[
    "StatementsService", Depends(get_statements_service)  # noqa: F821
]


def get_sales_desk_service(
    db: DbSession, current_user: CurrentUser
) -> "SalesDeskService":
    """Provide the Sales Desk analytics service on one read snapshot.

    Same contract as :func:`get_reports_service` (issue #45 mirrors the
    reports module): on PostgreSQL every dashboard / notification /
    overview / export request runs inside ONE read-only ``REPEATABLE
    READ`` transaction, so all its numbers are mutually consistent.
    """
    from app.modules.sales_desk.service import SalesDeskService

    _start_report_snapshot(db)
    return SalesDeskService(db, current_user=current_user)


SalesDeskServiceDep = Annotated["SalesDeskService", Depends(get_sales_desk_service)]
