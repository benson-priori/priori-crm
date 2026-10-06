"""Env-guarded staging demo seed: broad, status-diverse, time-distributed data.

Unlike ``scripts.seed_demo`` (one of everything, dated "today", development-only),
this script is meant to make a staging environment *look lived-in*: many
customers/vendors/documents across every status a state machine supports, and
a Sales Desk pipeline with deals in every stage plus won/lost/parked outcomes.

Built THROUGH THE SERVICE LAYER wherever a status is reached by a real
transition (mark_as_sent, approve_quote, convert_to_invoice, record_payment,
cancel, advance_stage, close, park, ...), so every invariant those methods
enforce (reference numbers, owner snapshots, optimistic-lock version bumps,
audit rows) is exercised exactly as in production.

Two things a document's *own* service methods cannot backdate, because
neither the create schemas nor any transition accepts them as input:

  - ``created_at`` / ``updated_at`` (server-generated on every model)
  - ``Deal.closed_at`` / ``DealActivity.activity_date`` (service-stamped "now")

For those, this script does a single, explicit, clearly-marked raw-UPDATE
backdating pass at the end (see ``_backdate_timestamps``) — spreading records
across the last ~90 days so month-over-month charts have something to show.
This never touches a computed financial column (totals/balances/versions);
it only moves *when the row is dated*, after the row already exists and its
totals are already correct.

Status coverage produced (business dates spread across the last ~90 days):

    Quotes:          draft, sent, approved, invoiced, expired
    Invoices:        draft, sent, partial, paid, overdue, canceled
    Purchase orders: draft, sent, paid
    Expenses:        pending, paid, overdue, canceled
    Customers:       active, inactive · individual + business
    Vendors:         active, inactive
    Deals:           open (every stage), won, lost, parked (future pipeline)

Properties:
    - Idempotent: checks one well-known sentinel customer email first: if it
      already exists, the whole run is a no-op (nothing here is safe to
      double-create — reference-number sequences, balances, and the sentinel
      check all assume single-run semantics).
    - Refuses to run in production (mirrors scripts.seed_user's guard, not
      scripts.seed_demo's stricter "development only" — this is meant to run
      on staging).

Usage::

    cd api
    alembic upgrade head
    python -m scripts.seed_staging_demo
"""

# ruff: noqa: I001 — import order below is load-bearing, not cosmetic; see
# the comment in front of the model imports.

from __future__ import annotations

import logging
import random
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from app.common import tenancy
from app.common.database import get_db_context
from app.common.reporting_time import reporting_date
from app.common.security import hash_password
from app.constants.enums import (
    BillingCurrency,
    Currency,
    CustomerStatus,
    CustomerType,
    Industry,
    PaymentMethod,
    TaxType,
    UserRole,
    VendorStatus,
)
from app.lib.config import settings

# Every model class imported together, before any *.service module, and in
# this exact block (isort/ruff sorts within a block but never merges this one
# into the block below). Getting this wrong is not cosmetic: several services
# build a joinedload(...) against a cross-module relationship at *import
# time* (e.g. ExpenseService references Expense.vendor as soon as
# app.modules.expenses.service is imported), which asks SQLAlchemy's
# declarative registry to resolve the string class name "Vendor" right then.
# That registry only knows about classes that have already been imported
# somewhere in the process — so importing a service before every model it can
# reach has been imported raises `InvalidRequestError: ... failed to locate a
# name ('Vendor')` at import time, not at call time, which is what made this
# fail immediately on the very first service import.
from app.modules.auth.models import User
from app.modules.customers.models import Customer
from app.modules.deals.models import Deal
from app.modules.expenses.models import Expense
from app.modules.invoices.models import Invoice
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import FIRST_ORGANISATION_ID, OwnerProfile
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.quotes.models import Quote
from app.modules.vendors.models import Vendor

from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import CustomerService
from app.modules.deals.schemas import DealCreate
from app.modules.deals.service import DealService
from app.modules.expenses.schemas import (
    ExpenseCreate,
    ExpenseLineItemCreate,
    ExpensePaymentCreate,
)
from app.modules.expenses.service import ExpenseService
from app.modules.invoices.schemas import (
    InvoiceCreate,
    InvoiceLineItemCreate,
    PaymentCreate,
)
from app.modules.invoices.service import InvoiceService
from app.modules.owner.schemas import OwnerProfileUpdate
from app.modules.owner.service import OwnerService
from app.modules.purchase_orders.schemas import (
    PurchaseOrderCreate,
    PurchaseOrderLineItemCreate,
    PurchaseOrderPaymentCreate,
)
from app.modules.purchase_orders.service import PurchaseOrderService
from app.modules.quotes.schemas import QuoteCreate, QuoteLineItemCreate
from app.modules.quotes.service import QuoteService
from app.modules.vendors.schemas import VendorCreate
from app.modules.vendors.service import VendorService

logger = logging.getLogger(__name__)

# Idempotency sentinel: if this customer exists, the whole run is a no-op.
SENTINEL_EMAIL = "staging.demo.sentinel@example.com"

# Demo-data variety only — never security-sensitive.
_RNG = random.Random(20260820)  # noqa: S311

TODAY = None  # set inside seed_staging_demo() once we're in the DB context

PRODUCTS = [
    "Microsoft 365 Business Premium",
    "Microsoft 365 Business Standard",
    "Microsoft 365 E3",
    "Microsoft 365 E5",
    "Exchange Online Plan 2",
    "Microsoft Teams Essentials",
]

WON_REASONS = [
    "Price & packaging",
    "Relationship / trust",
    "Product fit",
    "Migration & support offer",
    "Faster response than competitor",
]
LOST_REASONS = [
    "Price too high",
    "Lost to competitor",
    "Bad timing",
    "No budget",
    "Went direct to Microsoft",
    "No decision / went silent",
]

# --------------------------------------------------------------------------
# Date helpers — every business date fans out across the last ~90 days.
# --------------------------------------------------------------------------


def _ago(min_days: int, max_days: int) -> date:
    """A random date between ``max_days`` and ``min_days`` ago (inclusive)."""
    return TODAY - timedelta(days=_RNG.randint(min_days, max_days))


def _backdated_datetime(d: date) -> datetime:
    """A timestamp on date ``d`` at a plausible business hour, UTC."""
    return datetime(
        d.year, d.month, d.day, _RNG.randint(8, 17), _RNG.randint(0, 59), tzinfo=UTC
    )


# --------------------------------------------------------------------------
# Sales reps (Deal.owner_id needs a real User row)
# --------------------------------------------------------------------------

SALES_REPS = [
    ("Grace", "Wanjiru", "grace.wanjiru"),
    ("Kevin", "Otieno", "kevin.otieno"),
    ("Faith", "Njeri", "faith.njeri"),
    ("Brian", "Kiptoo", "brian.kiptoo"),
]


def _seed_sales_reps(db) -> list[User]:
    reps = []
    for first, last, slug in SALES_REPS:
        email = f"{slug}@prioritech-staging.demo"
        existing = db.query(User).filter(User.email == email).first()
        if existing is not None:
            _ensure_membership(db, existing)
            reps.append(existing)
            continue
        user = User(
            email=email,
            password_hash=hash_password("StagingDemo123!"),
            first_name=first,
            last_name=last,
            role=UserRole.MEMBER,
        )
        db.add(user)
        db.flush()
        _ensure_membership(db, user)
        reps.append(user)
    logger.info("Sales reps ready: %d", len(reps))
    return reps


def _ensure_default_organisation(db) -> None:
    with tenancy.bypass(db):
        profile = db.get(OwnerProfile, FIRST_ORGANISATION_ID)
        any_profile = db.query(OwnerProfile.id).first()
    if profile is not None:
        return
    if any_profile is not None:
        raise RuntimeError(
            "Cannot seed the default demo organisation because another "
            "organisation already exists."
        )

    db.add(
        OwnerProfile(
            id=FIRST_ORGANISATION_ID,
            slug="prioritech-demo",
            full_name="PrioriTech Demo Ltd",
        )
    )
    db.flush()


def _ensure_membership(db, user: User) -> None:
    if user.role not in {"admin", "manager", "member"}:
        return
    membership_id = (FIRST_ORGANISATION_ID, user.id)
    if db.get(OrganisationMembership, membership_id) is None:
        db.add(
            OrganisationMembership(
                owner_profile_id=FIRST_ORGANISATION_ID,
                user_id=user.id,
                role=user.role,
                status="active" if user.is_active else "deactivated",
            )
        )


# --------------------------------------------------------------------------
# Owner profile
# --------------------------------------------------------------------------


def _seed_owner(db) -> None:
    OwnerService(db).update(
        OwnerProfileUpdate(
            full_name="PrioriTech Demo Ltd",
            address="1 Demo Plaza, Upper Hill, Nairobi",
            email="hello@prioritech.example",
            phone="+254700000000",
            vat_enabled=True,
            vat_rate=0.16,
            tax_pin="P000000000X",
            website="prioritech.example",
            jurisdiction="KE",
        )
    )
    logger.info("Owner profile ready")


# --------------------------------------------------------------------------
# Customers — individual + business, active/inactive, all industries
# --------------------------------------------------------------------------

_BUSINESS_CUSTOMERS = [
    ("Acme Distributors Ltd", Industry.RETAIL),
    ("Baraka Logistics", Industry.LOGISTICS_TRANSPORT),
    ("Nairobi Fintech Hub", Industry.FINANCIAL_SERVICES),
    ("Uzima Health Partners", Industry.HEALTHCARE),
    ("Elimu Learning Group", Industry.EDUCATION),
    ("Savanna Safaris & Tours", Industry.HOSPITALITY_TOURISM),
    ("Mkulima Export Co-op", Industry.AGRICULTURE_EXPORT),
    ("Jubilee Cover Brokers", Industry.INSURANCE),
    ("Rift Valley Manufacturing", Industry.MANUFACTURING),
    ("Kilimo Consulting Group", Industry.PROFESSIONAL_SERVICES),
    ("Amani Community Trust", Industry.NGO_NON_PROFIT),
    ("Pwani Retail Holdings", Industry.RETAIL),
]

_INDIVIDUAL_CUSTOMERS = [
    ("Wanjiku", "Mwangi"),
    ("Otieno", "Ochieng"),
    ("Amina", "Hassan"),
    ("Peter", "Kariuki"),
    ("Naliaka", "Wafula"),
    ("Musyoka", "Mutua"),
    ("Chebet", "Kiprop"),
    ("Fatuma", "Ali"),
]


def _seed_customers(db) -> list[Customer]:
    svc = CustomerService(db)
    customers: list[Customer] = []

    for i, (name, industry) in enumerate(_BUSINESS_CUSTOMERS):
        email = f"contact{i}@{name.lower().split()[0]}.demo.example.com"
        status = CustomerStatus.ACTIVE
        if i == len(_BUSINESS_CUSTOMERS) - 1:
            status = CustomerStatus.INACTIVE

        customer = svc.create(
            CustomerCreate(
                customer_type=CustomerType.BUSINESS,
                company_name=name,
                first_name=_RNG.choice(["Ada", "James", "Mercy", "Sam"]),
                last_name=_RNG.choice(["Kamau", "Odhiambo", "Njoroge", "Wekesa"]),
                email=email,
                phone=f"+2547{_RNG.randint(10000000, 99999999)}",
                currency=Currency.KES,
                industry=industry,
                address=f"{_RNG.randint(1, 200)} Demo Street, Nairobi",
                country="KE",
            )
        )
        if status != CustomerStatus.ACTIVE:
            customer.status = status
        customers.append(customer)

    for i, (first, last) in enumerate(_INDIVIDUAL_CUSTOMERS):
        email = f"{first.lower()}.{last.lower()}{i}@demo.example.com"
        customer = svc.create(
            CustomerCreate(
                customer_type=CustomerType.INDIVIDUAL,
                first_name=first,
                last_name=last,
                email=email,
                phone=f"+2547{_RNG.randint(10000000, 99999999)}",
                currency=Currency.KES,
                country="KE",
            )
        )
        if i == 0:
            customer.status = CustomerStatus.INACTIVE
        customers.append(customer)

    db.flush()
    logger.info("Customers ready: %d", len(customers))
    return customers


# --------------------------------------------------------------------------
# Vendors
# --------------------------------------------------------------------------

_VENDORS = [
    "Office Supplies Co",
    "Nairobi IT Distributors",
    "Savanna Print & Design",
    "Coastal Freight Services",
    "Highland Cleaning Services",
    "Metro Facilities Ltd",
    "Rift Cloud Hosting",
    "Zawadi Catering Co",
]


def _seed_vendors(db) -> list[Vendor]:
    svc = VendorService(db)
    vendors = []
    for i, name in enumerate(_VENDORS):
        vendor = svc.create(
            VendorCreate(
                vendor_name=name,
                email=f"accounts{i}@{name.lower().split()[0]}.demo.example.com",
                phone_primary=f"+2547{_RNG.randint(10000000, 99999999)}",
                currency=Currency.KES,
                tax_id_pin=f"P{_RNG.randint(100000000, 999999999)}Y",
            )
        )
        if i in (6, 7):
            vendor.status = VendorStatus.INACTIVE
        vendors.append(vendor)
    db.flush()
    logger.info("Vendors ready: %d", len(vendors))
    return vendors


# --------------------------------------------------------------------------
# Quotes — draft, sent, approved, invoiced, expired
# --------------------------------------------------------------------------


def _quote_line_items() -> list[QuoteLineItemCreate]:
    return [
        QuoteLineItemCreate(
            item_name=_RNG.choice(["Consulting", "Licensing", "Implementation"]),
            description="Demo line item",
            quantity=Decimal(_RNG.randint(1, 5)),
            unit_price=Decimal(_RNG.randint(10, 200) * 1000),
            tax_type=TaxType.VAT_16,
        )
    ]


def _seed_quotes(db, customers: list[Customer]) -> tuple[list[Quote], list[Invoice]]:
    svc = QuoteService(db)
    business = [
        c
        for c in customers
        if c.customer_type == CustomerType.BUSINESS
        and c.status == CustomerStatus.ACTIVE
    ]
    quotes: list[Quote] = []
    invoices_from_quotes: list[Invoice] = []

    def _new(customer, txn_offset_range, due_days=14):
        txn = _ago(*txn_offset_range)
        return svc.create(
            QuoteCreate(
                customer_id=customer.id,
                transaction_date=txn,
                due_date=txn + timedelta(days=due_days),
                currency=Currency.KES,
                line_items=_quote_line_items(),
                notes="Staging demo quote.",
            )
        )

    # draft (recent)
    for c in _RNG.sample(business, 4):
        quotes.append(_new(c, (0, 20)))

    # sent, still within validity window
    for c in _RNG.sample(business, 3):
        q = _new(c, (0, 10))
        svc.mark_as_sent(q.id)
        quotes.append(q)

    # sent, due_date already past -> candidate for bulk_transition_expired
    for c in _RNG.sample(business, 3):
        txn = _ago(60, 90)
        q = svc.create(
            QuoteCreate(
                customer_id=c.id,
                transaction_date=txn,
                due_date=txn + timedelta(days=14),  # well before "today"
                currency=Currency.KES,
                line_items=_quote_line_items(),
                notes="Staging demo quote (will expire).",
            )
        )
        svc.mark_as_sent(q.id)
        quotes.append(q)

    # approved — due_days must clear the widest txn offset below (40) so
    # approve_quote's is_expired guard never rejects a backdated one.
    for c in _RNG.sample(business, 4):
        q = _new(c, (5, 40), due_days=45)
        svc.mark_as_sent(q.id)
        svc.approve_quote(q.id)
        quotes.append(q)

    # invoiced (converted) — same guard applies inside convert_to_invoice,
    # against the widest txn offset below (80).
    invoice_svc = InvoiceService(db)
    for c in _RNG.sample(business, 4):
        q = _new(c, (30, 80), due_days=85)
        svc.mark_as_sent(q.id)
        svc.approve_quote(q.id)
        result = svc.convert_to_invoice(q.id)
        quotes.append(q)
        invoices_from_quotes.append(invoice_svc.get_by_id(result["invoice_id"]))

    db.flush()
    logger.info(
        "Quotes ready: %d (+ %d invoices from conversion)",
        len(quotes),
        len(invoices_from_quotes),
    )
    return quotes, invoices_from_quotes


# --------------------------------------------------------------------------
# Invoices — draft, sent, partial, paid, overdue, canceled
# --------------------------------------------------------------------------


def _invoice_line_items() -> list[InvoiceLineItemCreate]:
    return [
        InvoiceLineItemCreate(
            item_name=_RNG.choice(["Implementation", "Support retainer", "Licensing"]),
            description="Demo line item",
            quantity=Decimal(_RNG.randint(1, 5)),
            unit_price=Decimal(_RNG.randint(10, 200) * 1000),
            tax_type=TaxType.VAT_16,
        )
    ]


def _seed_invoices(db, customers: list[Customer]) -> list[Invoice]:
    svc = InvoiceService(db)
    business = [
        c
        for c in customers
        if c.customer_type == CustomerType.BUSINESS
        and c.status == CustomerStatus.ACTIVE
    ]
    invoices: list[Invoice] = []

    def _new(customer, txn_offset_range, due_days=30):
        txn = _ago(*txn_offset_range)
        inv = svc.create(
            InvoiceCreate(
                customer_id=customer.id,
                transaction_date=txn,
                due_date=txn + timedelta(days=due_days),
                currency=Currency.KES,
                line_items=_invoice_line_items(),
                notes="Staging demo invoice.",
            )
        )
        return inv, txn

    # draft
    for c in _RNG.sample(business, 3):
        inv, _ = _new(c, (0, 15))
        invoices.append(inv)

    # sent, due in the future
    for c in _RNG.sample(business, 4):
        inv, _ = _new(c, (0, 10), due_days=30)
        svc.mark_as_sent(inv.id)
        invoices.append(inv)

    # partial payment
    for c in _RNG.sample(business, 3):
        inv, _ = _new(c, (10, 30), due_days=30)
        svc.mark_as_sent(inv.id)
        total = inv.total_due
        svc.record_payment(
            inv.id,
            PaymentCreate(
                amount=(total * Decimal("0.4")).quantize(Decimal("1")),
                payment_date=reporting_date(),
                payment_method=_RNG.choice(list(PaymentMethod)),
                reference=f"DEMO-PARTIAL-{uuid.uuid4().hex[:6]}",
            ),
        )
        invoices.append(inv)

    # paid in full
    for c in _RNG.sample(business, 5):
        inv, txn = _new(c, (20, 70), due_days=30)
        svc.mark_as_sent(inv.id)
        svc.record_payment(
            inv.id,
            PaymentCreate(
                amount=inv.total_due,
                payment_date=txn + timedelta(days=_RNG.randint(1, 20)),
                payment_method=_RNG.choice(list(PaymentMethod)),
                reference=f"DEMO-PAID-{uuid.uuid4().hex[:6]}",
            ),
        )
        invoices.append(inv)

    # overdue candidates: due_date well in the past, unpaid
    for c in _RNG.sample(business, 4):
        txn = _ago(60, 90)
        inv = svc.create(
            InvoiceCreate(
                customer_id=c.id,
                transaction_date=txn,
                due_date=txn + timedelta(days=14),
                currency=Currency.KES,
                line_items=_invoice_line_items(),
                notes="Staging demo invoice (will be overdue).",
            )
        )
        svc.mark_as_sent(inv.id)
        invoices.append(inv)

    # canceled
    for c in _RNG.sample(business, 2):
        inv, _ = _new(c, (5, 25))
        svc.cancel_invoice(inv.id)
        invoices.append(inv)

    db.flush()
    logger.info("Standalone invoices ready: %d", len(invoices))
    return invoices


# --------------------------------------------------------------------------
# Purchase orders — draft, sent, paid
# --------------------------------------------------------------------------


def _po_line_items() -> list[PurchaseOrderLineItemCreate]:
    return [
        PurchaseOrderLineItemCreate(
            item_name=_RNG.choice(["Laptops", "Office furniture", "Cloud credits"]),
            description="Demo line item",
            quantity=Decimal(_RNG.randint(1, 10)),
            unit_price=Decimal(_RNG.randint(5, 150) * 1000),
            tax_type=TaxType.VAT_16,
        )
    ]


def _seed_purchase_orders(db, vendors: list[Vendor]) -> list[PurchaseOrder]:
    svc = PurchaseOrderService(db)
    pos: list[PurchaseOrder] = []

    def _new(vendor, offset_range):
        order = _ago(*offset_range)
        return svc.create(
            PurchaseOrderCreate(
                vendor_id=vendor.id,
                order_date=order,
                delivery_date=order + timedelta(days=7),
                line_items=_po_line_items(),
                notes="Staging demo purchase order.",
            )
        ), order

    active_vendors = [v for v in vendors if v.status == VendorStatus.ACTIVE]

    for _ in range(4):
        po, _ = _new(_RNG.choice(active_vendors), (0, 20))
        pos.append(po)

    for _ in range(6):
        po, _ = _new(_RNG.choice(active_vendors), (10, 60))
        svc.mark_as_sent(po.id)
        pos.append(po)

    for _ in range(10):
        po, order = _new(_RNG.choice(active_vendors), (20, 90))
        svc.mark_as_sent(po.id)
        svc.record_payment(
            po.id,
            PurchaseOrderPaymentCreate(
                amount=po.total,
                payment_date=order + timedelta(days=_RNG.randint(1, 15)),
                reference=f"DEMO-PO-PAY-{uuid.uuid4().hex[:6]}",
                currency=po.currency,
                exchange_rate=Decimal("1"),
            ),
        )
        pos.append(po)

    db.flush()
    logger.info("Purchase orders ready: %d", len(pos))
    return pos


# --------------------------------------------------------------------------
# Expenses — pending, paid, overdue, canceled
# --------------------------------------------------------------------------


def _expense_line_items() -> list[ExpenseLineItemCreate]:
    return [
        ExpenseLineItemCreate(
            item_name=_RNG.choice(["Utilities", "Repairs", "Subscriptions", "Travel"]),
            description="Demo line item",
            quantity=Decimal(1),
            unit_price=Decimal(_RNG.randint(3, 80) * 1000),
            tax_type=TaxType.VAT_16,
        )
    ]


def _seed_expenses(db, vendors: list[Vendor]) -> list[Expense]:
    svc = ExpenseService(db)
    active_vendors = [v for v in vendors if v.status == VendorStatus.ACTIVE]
    expenses: list[Expense] = []

    def _new(vendor, offset_range, due_days=21):
        exp_date = _ago(*offset_range)
        return svc.create(
            ExpenseCreate(
                vendor_id=vendor.id,
                expense_date=exp_date,
                due_date=exp_date + timedelta(days=due_days),
                currency=Currency.KES,
                line_items=_expense_line_items(),
                notes="Staging demo expense.",
            )
        ), exp_date

    for _ in range(4):
        exp, _ = _new(_RNG.choice(active_vendors), (0, 15))
        expenses.append(exp)

    for _ in range(6):
        exp, exp_date = _new(_RNG.choice(active_vendors), (15, 70))
        svc.record_payment(
            exp.id,
            ExpensePaymentCreate(
                amount=exp.total_due,
                payment_date=exp_date + timedelta(days=_RNG.randint(1, 15)),
                reference=f"DEMO-EXP-PAY-{uuid.uuid4().hex[:6]}",
            ),
        )
        expenses.append(exp)

    for _ in range(6):
        exp, _ = _new(_RNG.choice(active_vendors), (60, 90), due_days=14)
        expenses.append(exp)  # left unpaid, due_date in the past -> overdue sweep

    for _ in range(3):
        exp, _ = _new(_RNG.choice(active_vendors), (5, 25))
        svc.cancel(exp.id)
        expenses.append(exp)

    db.flush()
    logger.info("Expenses ready: %d", len(expenses))
    return expenses


# --------------------------------------------------------------------------
# Deals — open (every stage), won, lost, parked (future pipeline)
# --------------------------------------------------------------------------


def _seed_deals(db, customers: list[Customer], reps: list[User]) -> list[Deal]:
    business = [
        c
        for c in customers
        if c.customer_type == CustomerType.BUSINESS
        and c.status == CustomerStatus.ACTIVE
    ]
    deals: list[Deal] = []

    def _rep_service(rep: User) -> DealService:
        return DealService(db, current_user=rep)

    def _new_deal(customer, rep) -> Deal:
        return _rep_service(rep).create(
            DealCreate(
                customer_id=customer.id,
                owner_id=rep.id,
                product=_RNG.choice(PRODUCTS),
                seats=_RNG.randint(5, 200),
                value=Decimal(_RNG.randint(20, 500) * 1000),
                currency=_RNG.choice([BillingCurrency.KES, BillingCurrency.USD]),
            ),
            user_id=rep.id,
        )

    # Open deals spread across every pipeline stage (3 per stage).
    for _ in range(3):
        for advances in range(4):  # 0..3 advances -> activation..negotiation
            customer = _RNG.choice(business)
            rep = _RNG.choice(reps)
            deal = _new_deal(customer, rep)
            svc = _rep_service(rep)
            for _step in range(advances):
                svc.advance_stage(deal.id, note="Progressing through discovery calls.")
            deals.append(deal)

    # Won deals (also exercises the automatic Onboarding creation).
    for _ in range(6):
        customer = _RNG.choice(business)
        rep = _RNG.choice(reps)
        deal = _new_deal(customer, rep)
        svc = _rep_service(rep)
        for _step in range(_RNG.randint(0, 3)):
            svc.advance_stage(deal.id, note="Progressing through discovery calls.")
        svc.close(
            deal.id,
            result="won",
            reason=_RNG.choice(WON_REASONS),
            note="Closed won — contract signed.",
        )
        deals.append(deal)

    # Lost deals.
    for _ in range(6):
        customer = _RNG.choice(business)
        rep = _RNG.choice(reps)
        deal = _new_deal(customer, rep)
        svc = _rep_service(rep)
        for _step in range(_RNG.randint(0, 3)):
            svc.advance_stage(deal.id, note="Progressing through discovery calls.")
        svc.close(
            deal.id,
            result="lost",
            reason=_RNG.choice(LOST_REASONS),
            note="Closed lost — prospect went quiet.",
        )
        deals.append(deal)

    # Parked (future pipeline / prospects to re-engage).
    for _ in range(5):
        customer = _RNG.choice(business)
        rep = _RNG.choice(reps)
        deal = _new_deal(customer, rep)
        svc = _rep_service(rep)
        svc.park(
            deal.id,
            parked_until=TODAY + timedelta(days=_RNG.randint(7, 45)),
            note="Budget freeze — re-engage next quarter.",
        )
        deals.append(deal)

    db.flush()
    logger.info("Deals ready: %d", len(deals))
    return deals


# --------------------------------------------------------------------------
# Overdue / expired sweep — the same nightly-scheduler methods production uses.
# --------------------------------------------------------------------------


def _run_overdue_sweeps(db) -> None:
    n_quotes = QuoteService(db).bulk_transition_expired()
    n_invoices = InvoiceService(db).bulk_transition_overdue()
    n_expenses = ExpenseService(db).bulk_transition_overdue()
    db.flush()
    logger.info(
        "Overdue/expired sweep: %d quotes expired, %d invoices overdue, "
        "%d expenses overdue",
        n_quotes,
        n_invoices,
        n_expenses,
    )


# --------------------------------------------------------------------------
# Timestamp backdating — the one place this script reaches past the service
# layer. Only touches created_at/updated_at (and, for deals, closed_at /
# DealActivity.activity_date) — never a computed financial column, never a
# status, never a version. Every row already exists and is already correct;
# this only changes *when it is dated* so month-over-month charts have
# something to show instead of one spike on seed day.
# --------------------------------------------------------------------------


def _backdate_timestamps(
    db,
    customers: list[Customer],
    vendors: list[Vendor],
    quotes: list[Quote],
    invoices: list[Invoice],
    purchase_orders: list[PurchaseOrder],
    expenses: list[Expense],
    deals: list[Deal],
) -> None:
    def _set_created(model, row_id, when: datetime) -> None:
        # model.__tablename__ is a hardcoded attribute off one of the six
        # SQLAlchemy model classes this module imports — never user input —
        # so there is nothing here for a caller to inject.
        db.execute(
            text(
                f"UPDATE {model.__tablename__} SET created_at = :ts, updated_at = :ts "  # noqa: S608
                f"WHERE id = :id"
            ),
            {"ts": when, "id": row_id},
        )

    for c in customers:
        _set_created(Customer, c.id, _backdated_datetime(_ago(0, 90)))
    for v in vendors:
        _set_created(Vendor, v.id, _backdated_datetime(_ago(0, 90)))
    for q in quotes:
        _set_created(Quote, q.id, _backdated_datetime(q.transaction_date))
    for inv in invoices:
        _set_created(Invoice, inv.id, _backdated_datetime(inv.transaction_date))
    for po in purchase_orders:
        _set_created(PurchaseOrder, po.id, _backdated_datetime(po.order_date))
    for exp in expenses:
        _set_created(Expense, exp.id, _backdated_datetime(exp.expense_date))

    for deal in deals:
        created = _backdated_datetime(_ago(15, 90))
        db.execute(
            text(
                "UPDATE deals SET created_at = :ts, updated_at = :ts, "
                "closed_at = CASE WHEN closed_at IS NOT NULL THEN :closed ELSE NULL END "
                "WHERE id = :id"
            ),
            {
                "ts": created,
                "closed": created + timedelta(days=_RNG.randint(1, 14)),
                "id": deal.id,
            },
        )
        db.execute(
            text("UPDATE deal_activities SET activity_date = :d WHERE deal_id = :id"),
            {"d": created.date(), "id": deal.id},
        )

    db.flush()
    logger.info("Backdated timestamps across customers/vendors/documents/deals.")


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def seed_staging_demo() -> None:
    global TODAY

    if settings.ENVIRONMENT == "production":
        raise SystemExit(
            "Refusing to seed staging demo data: ENVIRONMENT is 'production'. "
            "This script is for development/staging only."
        )

    with tenancy.organisation_scope(FIRST_ORGANISATION_ID), get_db_context() as db:
        _ensure_default_organisation(db)
        existing = db.query(Customer).filter(Customer.email == SENTINEL_EMAIL).first()
        if existing is not None:
            logger.info(
                "Sentinel customer already present (%s) — staging demo data "
                "already seeded, nothing to do.",
                SENTINEL_EMAIL,
            )
            return

        developer = db.query(User).filter(User.email == "dev@example.com").first()
        if developer is not None:
            _ensure_membership(db, developer)

        TODAY = reporting_date()

        _seed_owner(db)
        reps = _seed_sales_reps(db)
        customers = _seed_customers(db)

        # Sentinel: created last among customers so a partial failed run
        # never leaves it behind and falsely blocks a retry.
        sentinel = CustomerService(db).create(
            CustomerCreate(
                customer_type=CustomerType.INDIVIDUAL,
                first_name="Staging",
                last_name="Sentinel",
                email=SENTINEL_EMAIL,
                phone="+254700000001",
                currency=Currency.KES,
                country="KE",
            )
        )
        customers.append(sentinel)

        vendors = _seed_vendors(db)

        quotes, invoices_from_quotes = _seed_quotes(db, customers)
        standalone_invoices = _seed_invoices(db, customers)
        invoices = invoices_from_quotes + standalone_invoices

        purchase_orders = _seed_purchase_orders(db, vendors)
        expenses = _seed_expenses(db, vendors)

        deals = _seed_deals(db, customers, reps)

        _run_overdue_sweeps(db)

        _backdate_timestamps(
            db, customers, vendors, quotes, invoices, purchase_orders, expenses, deals
        )

        # get_db_context() owns the commit on successful exit.
        logger.info(
            "Staging demo seed complete: %d customers, %d vendors, %d quotes, "
            "%d invoices, %d purchase orders, %d expenses, %d deals.",
            len(customers),
            len(vendors),
            len(quotes),
            len(invoices),
            len(purchase_orders),
            len(expenses),
            len(deals),
        )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    seed_staging_demo()


if __name__ == "__main__":
    main()
