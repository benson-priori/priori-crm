"""The centralized overdue predicate.

Invoices and quotes derive overdue and expired themselves: see
test_core_sales.py, which also covers the nightly overdue email.
"""

from datetime import date, timedelta

from app.common.reporting_time import check_is_overdue


class TestCentralizedPredicate:
    def test_terminal_statuses_are_not_overdue(self):
        as_of_date = date(2026, 7, 22)
        yesterday = as_of_date - timedelta(days=1)

        # Invoice terminal set
        assert (
            check_is_overdue(
                "sent", yesterday, {"paid", "canceled"}, as_of_date=as_of_date
            )
            is True
        )
        assert (
            check_is_overdue(
                "paid", yesterday, {"paid", "canceled"}, as_of_date=as_of_date
            )
            is False
        )
        # Quote terminal set
        assert (
            check_is_overdue(
                "sent", yesterday, {"approved", "invoiced"}, as_of_date=as_of_date
            )
            is True
        )
        assert (
            check_is_overdue(
                "approved", yesterday, {"approved", "invoiced"}, as_of_date=as_of_date
            )
            is False
        )

    def test_future_due_date_is_not_overdue(self):
        as_of_date = date(2026, 7, 22)
        tomorrow = as_of_date + timedelta(days=1)

        assert check_is_overdue("sent", tomorrow, as_of_date=as_of_date) is False
