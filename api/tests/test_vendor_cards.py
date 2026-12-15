"""The purchase order, payments and bills cards on the vendor page."""

from decimal import Decimal

from app.modules.vendors.service import VendorService
from tests.purchase_helpers import bill, make_expense, make_order, make_vendor
from tests.purchase_helpers import pay_vendor as pay
from tests.sales_helpers import day, line


def _card(card) -> tuple:
    return (
        card.count,
        Decimal(card.total),
        Decimal(card.paid_total),
        Decimal(card.pending_total),
    )


def test_cards_count_what_each_document_is_for_the_vendor(db):
    vendor = make_vendor(db)
    billed = make_order(db, vendor, "received", lines=[line("300.00")])
    expense = bill(db, billed)
    make_order(db, vendor, "sent", lines=[line("200.00")])
    make_order(db, vendor, "canceled", lines=[line("999.00")])
    pay(db, expense, "100.00")
    service, period = VendorService(db), (day(-30), day(0))

    orders = service.get_purchase_orders_card(vendor.id, *period, 1, 10)
    # Part of the order's value is billed, the rest is still a commitment.
    assert _card(orders) == (2, Decimal("500"), Decimal("300"), Decimal("200"))
    assert {row.payment_state for row in orders.items} == {"billed", "not_billed"}

    payments = service.get_payments_card(vendor.id, *period, 1, 10)
    assert (payments.count, Decimal(payments.total)) == (1, Decimal("100"))

    bills = service.get_bills_card(vendor.id, *period, 1, 10)
    assert _card(bills) == (1, Decimal("300"), Decimal("100"), Decimal("200"))


def test_cards_leave_out_other_dates_and_other_vendors(db):
    vendor = make_vendor(db)
    expense = make_expense(db, vendor, dated=-60, lines=[line("50.00")])
    pay(db, expense, "50.00", dated=-50)
    make_expense(db, make_vendor(db))
    service, period = VendorService(db), (day(-30), day(0))

    for card in (service.get_bills_card, service.get_payments_card):
        assert card(vendor.id, *period, 1, 10).count == 0
        assert card(vendor.id, day(-60), day(-50), 1, 10).count == 1
