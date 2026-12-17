import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  expenseBody,
  expenseChanges,
  expenseField,
  expenseSchema,
  expenseToForm,
  isOneAmount,
  newExpense,
} from "../src/lib/expenses/form.ts";
import { periodDates, periodOf } from "../src/lib/periods.ts";

const TODAY = "2026-12-17";
const typed = {
  ...newExpense({ today: TODAY, tax: "vat_16" }),
  partyId: "v1",
  description: "Rent, December",
  amount: "85,000",
};
const says = (changes: Partial<typeof typed>) =>
  expenseSchema(TODAY, { isNew: true })
    .safeParse({ ...typed, ...changes })
    .error?.issues.map(({ path }) => path.join("."));

describe("a new expense", () => {
  const read = (changes: Partial<typeof typed> = {}) =>
    expenseSchema(TODAY, { isNew: true }).parse({ ...typed, ...changes });

  it("is one line of its amount", () => {
    const body = expenseBody(read(), "KES");
    assert.deepEqual(body.lineItems, [
      {
        itemName: "Rent, December",
        description: "",
        quantity: "1",
        unitPrice: "85000",
        taxType: "vat_16",
      },
    ]);
    // Left empty, it follows the vendor's terms.
    assert.equal(body.dueDate, null);
    assert.equal(body.payment, null);
  });

  it("sends a rate only for another currency", () => {
    const values = read({ exchangeRate: "129.5" });
    assert.equal(expenseBody(values, "KES").exchangeRate, null);
    assert.equal(expenseBody(values, "USD").exchangeRate, "129.5");
  });

  it("can be paid already, with a reference unless it was cash", () => {
    assert.deepEqual(says({ paid: true }), ["paymentReference"]);
    assert.equal(says({ paid: true, paymentMethod: "cash" }), undefined);
    const values = read({ paid: true, paymentReference: "QWE123" });
    assert.deepEqual(expenseBody(values, "KES").payment, {
      paymentMethod: "bank_transfer",
      reference: "QWE123",
    });
  });

  it("is not in the future, free, or due before its date", () => {
    assert.deepEqual(says({ date: "2026-12-18" }), ["date"]);
    assert.deepEqual(says({ amount: "0" }), ["amount"]);
    assert.deepEqual(says({ dueDate: "2026-12-16" }), ["dueDate"]);
  });
});

type Saved = Parameters<typeof expenseToForm>[0];
const line = {
  id: "l1",
  item_name: "Rent, December",
  description: "",
  quantity: "1.00",
  unit_price: "85000.00",
  tax_type: "vat_16",
};
const saved = {
  vendor_id: "v1",
  category: "Rent & utilities",
  description: "Rent, December",
  expense_date: "2026-12-01",
  due_date: "2026-12-31",
  vendor_reference: "R-12",
  vat_enabled: false,
  notes: null,
  line_items: [line],
} as unknown as Saved;

describe("changing an expense", () => {
  const changes = (expense: Saved, edits: Partial<typeof typed>) =>
    expenseChanges(
      expense,
      expenseSchema(TODAY, {
        isNew: false,
        fixedAmount: !isOneAmount(expense),
      }).parse({ ...expenseToForm(expense), ...edits })
    );

  it("sends only what changed", () => {
    assert.deepEqual(changes(saved, {}), {});
    assert.deepEqual(changes(saved, { amount: "85000" }), {});
    assert.deepEqual(changes(saved, { reference: "" }), {
      vendorReference: null,
    });
    assert.equal(
      changes(saved, { amount: "90000" }).lineItems?.[0]?.unitPrice,
      "90000"
    );
  });

  it("leaves the lines of one that has more to it", () => {
    const others = [
      { ...saved, purchase_order_id: "p1" },
      { ...saved, line_items: [line, line] },
      { ...saved, discount_percentage: "5.00" },
      { ...saved, vat_enabled: true },
      { ...saved, line_items: [{ ...line, quantity: "2.00" }] },
    ] as Saved[];
    for (const other of others) {
      assert.equal(isOneAmount(other), false);
      assert.deepEqual(changes(other, { description: "Rent" }), {
        description: "Rent",
      });
    }
  });

  it("puts what the API refuses beside its field", () => {
    assert.equal(expenseField("line_items[0].unit_price"), "amount");
    assert.equal(expenseField("expense_date"), "date");
    assert.equal(expenseField("payment.reference"), "paymentReference");
  });
});

describe("the periods of a list", () => {
  const dates = (...args: Parameters<typeof periodDates>) =>
    Object.values(periodDates(...args)).join(" ");

  it("are whole months, quarters and years", () => {
    assert.equal(dates("month", TODAY), "2026-12-01 2026-12-31");
    assert.equal(dates("last-month", TODAY), "2026-11-01 2026-11-30");
    assert.equal(dates("quarter", TODAY), "2026-10-01 2026-12-31");
    assert.equal(dates("year", TODAY), "2026-01-01 2026-12-31");
  });

  it("cross the end of a year and a leap day", () => {
    assert.equal(dates("last-month", "2027-01-31"), "2026-12-01 2026-12-31");
    assert.equal(dates("month", "2028-02-10"), "2028-02-01 2028-02-29");
    assert.equal(dates("12-months", TODAY), "2025-12-18 2026-12-17");
    assert.equal(dates("12-months", "2028-02-29"), "2027-03-01 2028-02-29");
  });

  it("are known again from their dates", () => {
    const { dateFrom, dateTo } = periodDates("quarter", TODAY);
    assert.equal(periodOf(dateFrom, dateTo, TODAY), "quarter");
    assert.equal(periodOf(dateFrom, undefined, TODAY), undefined);
  });
});
