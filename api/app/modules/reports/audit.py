"""Authorization and append-only access auditing for financial reports."""

import logging
import uuid
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request

from app.common import tenancy
from app.common.audit import record_audit_event
from app.common.dependencies import CurrentUser, DbSession
from app.common.exceptions import BadRequestException, ForbiddenException
from app.common.report_periods import Comparison
from app.common.reporting_time import reporting_date
from app.constants.enums import PRIVILEGED_ROLES, UserRole
from app.modules.settings import cache
from app.modules.statements.schemas import RangePreset, ReportPeriod

logger = logging.getLogger(__name__)

REPORT_VIEW_ROLES = PRIVILEGED_ROLES
REPORT_EXPORT_ROLES = PRIVILEGED_ROLES
_REPORT_AUDIT_NAMESPACE = uuid.UUID("1d859bbe-b71b-4b37-9ab7-b6dc8eb81e68")
_FILTER_KEYS = (
    "status",
    "source",
    "direction",
    "section",
    "customerId",
    "vendorId",
    "estimatedOnly",
    "taxType",
    "taxRate",
    "page",
    "per_page",
    "withTotal",
)
_EXPORT_SUFFIXES = ("/export", "/pdf")


def _report_type(path: str) -> str:
    if path.endswith("/dashboard"):
        return "dashboard"
    if "/aged-receivables" in path:
        return "aged_receivables"
    if "/aged-payables" in path:
        return "aged_payables"
    if "/statements/cashflow" in path:
        return "cashflow"
    if "/statements/" in path:
        return "income_statement"
    if "/purchases" in path:
        return "purchases"
    if "/taxes" in path:
        return "vat_reconciliation_estimate"
    return "sales"


def _period_context(request: Request) -> dict[str, str | None]:
    if "/aged-" in request.url.path:
        return {"as_of_date": reporting_date().isoformat()}

    raw_range = request.query_params.get("range", RangePreset.THIS_YEAR.value)
    raw_from = request.query_params.get("dateFrom")
    raw_to = request.query_params.get("dateTo")
    try:
        period = ReportPeriod.resolve(
            RangePreset(raw_range),
            date.fromisoformat(raw_from) if raw_from else None,
            date.fromisoformat(raw_to) if raw_to else None,
            Comparison(request.query_params.get("compare", Comparison.PREVIOUS)),
        )
        return {
            "date_from": period.date_from.isoformat(),
            "date_to": period.date_to.isoformat(),
            "comparison": period.comparison.value,
        }
    except (BadRequestException, ValueError, TypeError):
        # Endpoint validation remains authoritative; the audit trail keeps the
        # submitted values for a failed request without turning auditing into a
        # second request parser.
        return {"date_from": raw_from, "date_to": raw_to, "range": raw_range}


def _filters(request: Request) -> dict[str, str | bool]:
    filters: dict[str, str | bool] = {
        key: request.query_params[key]
        for key in _FILTER_KEYS
        if key in request.query_params
    }
    if request.query_params.get("search"):
        filters["search_present"] = True
    return filters


def _append_audit(
    db: DbSession,
    *,
    actor_id,
    report_type: str,
    action: str,
    payload: dict,
) -> None:
    """Append one audit row using the request-scoped database session."""
    record_audit_event(
        db,
        actor_id=actor_id,
        entity_type="financial_report",
        entity_id=uuid.uuid5(_REPORT_AUDIT_NAMESPACE, report_type),
        action=action,
        after=payload,
    )


def _organisation_stamp() -> str | None:
    """The organisation in scope for the request, as text, for the stamp."""
    organisation = tenancy.organisation_id()
    return str(organisation) if organisation else None


def _payload(
    request: Request,
    *,
    report_type: str,
    success: bool,
    failure: str | None,
    period: dict[str, str | None],
) -> dict:
    return {
        "request_id": getattr(request.state, "request_id", None),
        "success": success,
        "failure": failure,
        "report_type": report_type,
        "period": period,
        # Absent from the request: the organisation's reporting currency.
        "currency": request.query_params.get("currency")
        or cache.current().money.reporting_currency,
        "filters": _filters(request),
        "export_metrics": getattr(request.state, "report_export_metrics", None),
        "deployment_boundary": "multi_tenant",
        "owner_profile_id": _organisation_stamp(),
    }


def _remove_unserved_export(request: Request) -> None:
    """Remove a generated file when fail-closed auditing blocks its response."""
    export_path = getattr(request.state, "report_export_path", None)
    if not export_path:
        return

    try:
        Path(export_path).unlink(missing_ok=True)
    except OSError:
        logger.warning(
            "Failed to remove unserved report export",
            extra={"export_path": str(export_path)},
            exc_info=True,
        )


@contextmanager
def _audited(
    request: Request, db: DbSession, current_user: CurrentUser
) -> Iterator[None]:
    """Record the request, served or refused, in the same session.

    Fail-closed: without the record, nothing is served.
    """
    exported = request.url.path.endswith(_EXPORT_SUFFIXES)
    action = "report_export" if exported else "report_view"
    report_type = _report_type(request.url.path)
    period = _period_context(request)
    try:
        yield
    except Exception as exc:
        db.rollback()
        try:
            _append_audit(
                db,
                actor_id=current_user.id,
                report_type=report_type,
                action=action,
                payload=_payload(
                    request,
                    report_type=report_type,
                    success=False,
                    failure=type(exc).__name__,
                    period=period,
                ),
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Failed to persist failed financial report audit")
        _remove_unserved_export(request)
        raise
    else:
        try:
            if db.in_transaction():
                db.commit()
            _append_audit(
                db,
                actor_id=current_user.id,
                report_type=report_type,
                action=action,
                payload=_payload(
                    request,
                    report_type=report_type,
                    success=True,
                    failure=None,
                    period=period,
                ),
            )
            db.commit()
        except Exception:
            db.rollback()
            _remove_unserved_export(request)
            logger.exception("Failed to persist successful financial report audit")
            raise


def authorize_and_audit_report_access(
    request: Request,
    db: DbSession,
    current_user: CurrentUser,
) -> Generator[None, None, None]:
    """Default-deny report access, audited whether it is allowed or not."""
    exported = request.url.path.endswith(_EXPORT_SUFFIXES)
    with _audited(request, db, current_user):
        if UserRole(current_user.role) not in (
            REPORT_EXPORT_ROLES if exported else REPORT_VIEW_ROLES
        ):
            raise ForbiddenException(
                "Financial reports require an administrator or manager role"
            )
        yield


def audited_financials(
    request: Request,
    db: DbSession,
    current_user: CurrentUser,
) -> Generator[bool, None, None]:
    """Whether a page anyone may open can include report figures.

    Those who may view the reports get them, and the request is audited like a
    report. Everyone else gets the page without them.
    """
    if UserRole(current_user.role) not in REPORT_VIEW_ROLES:
        yield False
        return
    with _audited(request, db, current_user):
        yield True


ReportFigures = Annotated[bool, Depends(audited_financials, scope="function")]
