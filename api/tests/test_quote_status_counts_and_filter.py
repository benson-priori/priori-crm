"""Quote status counts and multi-status list filtering.

Regression cover for the Quotes tab bug:

  * ``status_counts`` must count the stored EXPIRED status, not derive
    expiry from ``due_date``. The old CASE both double-counted past-due
    sent/draft rows and ignored rows already transitioned to EXPIRED, so
    ``all`` came out larger than the visible tabs summed.

  * ``list_quotes`` must honour ``statuses`` (OR over several) so the Sent
    tab — which spans sent + approved — shows exactly the rows its count
    promises.
"""

from datetime import date, timedelta
from decimal import Decimal

from app.common.pagination import PaginationParams
from app.constants.enums import Currency, CustomerStatus, QuoteStatus
from app.modules.customers.models import Customer
from app.modules.quotes.models import Quote
from app.modules.quotes.schemas import QuoteFilterParams
from app.modules.quotes.service import QuoteService


def _customer(db, email="quote-counts@acme.test") -> Customer:
    c = Customer(
        customer_type="business",
        company_name="Acme",
        first_name="Ada",
        last_name="L",
        email=email,
        phone="+254700000000",
        currency=Currency.KES,
        status=CustomerStatus.ACTIVE,
    )
    db.add(c)
    db.flush()
    return c


def _quote(db, customer, *, status, number, due_offset_days=30) -> Quote:
    today = date.today()
    due_date = today + timedelta(days=due_offset_days)
    # The schema enforces due_date >= transaction_date. For a past-due quote
    # (negative offset) the transaction predates the due date, so anchor the
    # transaction well before the due date rather than at "today".
    transaction_date = min(today, due_date - timedelta(days=30))
    q = Quote(
        quote_number=number,
        quote_reference=number.replace("QTE", "QT"),
        customer_id=customer.id,
        transaction_date=transaction_date,
        due_date=due_date,
        currency=Currency.KES,
        status=status,
        subtotal=Decimal("100.00"),
        tax_total=Decimal("0.00"),
        total_due=Decimal("100.00"),
        version=1,
    )
    db.add(q)
    db.flush()
    return q


def _seed_one_of_each(db, customer) -> None:
    """One quote in every status; the EXPIRED one is also past its due date,
    which is exactly the row the old derived-expiry logic mishandled."""
    _quote(db, customer, status=QuoteStatus.DRAFT, number="QTE-C-DRAFT")
    _quote(db, customer, status=QuoteStatus.SENT, number="QTE-C-SENT")
    _quote(db, customer, status=QuoteStatus.APPROVED, number="QTE-C-APPR")
    _quote(db, customer, status=QuoteStatus.INVOICED, number="QTE-C-INV")
    _quote(
        db,
        customer,
        status=QuoteStatus.EXPIRED,
        number="QTE-C-EXP",
        due_offset_days=-10,
    )


class TestStatusCounts:
    def test_counts_match_stored_status_and_sum_to_all(self, db):
        _seed_one_of_each(db, _customer(db))

        counts = QuoteService(db).get_status_counts()

        assert counts.draft == 1
        assert counts.sent == 1
        assert counts.approved == 1
        assert counts.invoiced == 1
        # The stored EXPIRED row is counted once, as itself — not derived
        # from due_date, and not folded into sent.
        assert counts.expired == 1
        assert counts.all == 5
        # The invariant the bug broke: every quote lands in exactly one
        # status bucket, so the buckets sum to the total.
        assert (
            counts.draft
            + counts.sent
            + counts.approved
            + counts.invoiced
            + counts.expired
            == counts.all
        )

    def test_past_due_sent_is_not_counted_as_expired(self, db):
        """A SENT quote whose due date has passed but which the expiry job
        has not yet transitioned stays in `sent` — expiry is a stored
        status, not a due-date derivation."""
        customer = _customer(db, email="quote-pastdue@acme.test")
        _quote(
            db,
            customer,
            status=QuoteStatus.SENT,
            number="QTE-PD-SENT",
            due_offset_days=-5,
        )

        counts = QuoteService(db).get_status_counts()

        assert counts.sent == 1
        assert counts.expired == 0
        assert counts.all == 1


class TestMultiStatusFilter:
    def test_statuses_returns_union(self, db):
        _seed_one_of_each(db, _customer(db, email="quote-filter@acme.test"))
        service = QuoteService(db)

        result = service.list_quotes(
            PaginationParams(page=1, per_page=50, with_total=True),
            QuoteFilterParams(statuses=[QuoteStatus.SENT, QuoteStatus.APPROVED]),
        )

        statuses = {row.status for row in result.items}
        assert statuses == {QuoteStatus.SENT, QuoteStatus.APPROVED}
        assert result.metadata.total == 2

    def test_statuses_takes_precedence_over_status(self, db):
        _seed_one_of_each(db, _customer(db, email="quote-prec@acme.test"))
        service = QuoteService(db)

        # status says draft, statuses says sent+approved: statuses wins.
        result = service.list_quotes(
            PaginationParams(page=1, per_page=50, with_total=True),
            QuoteFilterParams(
                status=QuoteStatus.DRAFT,
                statuses=[QuoteStatus.SENT, QuoteStatus.APPROVED],
            ),
        )

        statuses = {row.status for row in result.items}
        assert statuses == {QuoteStatus.SENT, QuoteStatus.APPROVED}

    def test_single_status_still_works(self, db):
        _seed_one_of_each(db, _customer(db, email="quote-single@acme.test"))
        service = QuoteService(db)

        result = service.list_quotes(
            PaginationParams(page=1, per_page=50, with_total=True),
            QuoteFilterParams(status=QuoteStatus.EXPIRED),
        )

        assert result.metadata.total == 1
        assert result.items[0].status == QuoteStatus.EXPIRED
