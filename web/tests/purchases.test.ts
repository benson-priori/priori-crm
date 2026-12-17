import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { paymentSchema } from "../src/lib/payments.ts";
import {
  vendorStatementData,
  type VendorStatement,
} from "../src/lib/statements/vendor.ts";
import {
  newVendor,
  termOptions,
  termsText,
  vendorChanges,
  vendorSchema,
} from "../src/lib/vendors/form.ts";

describe("the vendor form", () => {
  const typed = { ...newVendor("KES"), vendorName: " Made-up Supplies " };

  it("needs only a name, and sends what is empty as null", () => {
    const values = vendorSchema.parse(typed);
    assert.equal(values.vendorName, "Made-up Supplies");
    assert.equal(values.email, null);
    assert.equal(values.city, null);
    assert.equal(values.paymentTermsDays, null);
    assert.equal(
      vendorSchema.safeParse({ ...typed, vendorName: " " }).success,
      false
    );
  });

  it("keeps terms of no days apart from no terms", () => {
    const { paymentTermsDays } = vendorSchema.parse({
      ...typed,
      paymentTermsDays: "0",
    });
    assert.equal(paymentTermsDays, 0);
    assert.equal(termsText(0), "On receipt");
    assert.equal(termsText(null), null);
  });

  it("offers the terms in use when they are not a usual number", () => {
    const values = (current: string) =>
      termOptions(current).map(({ value }) => value);
    assert.deepEqual(values(""), ["0", "7", "14", "30", "45", "60"]);
    assert.deepEqual(values("21"), ["0", "7", "14", "21", "30", "45", "60"]);
  });

  it("sends only what changed", () => {
    const opened = { ...typed, city: "Nairobi" };
    const values = vendorSchema.parse({ ...opened, city: "" });
    assert.deepEqual(vendorChanges(opened, values), { city: null });
    assert.deepEqual(vendorChanges(opened, vendorSchema.parse(opened)), {});
  });
});

describe("a payment on an expense", () => {
  it("names the expense in what it says", () => {
    const { error } = paymentSchema("expense", "2026-12-01", "2026-12-16").safeParse({
      documentId: "",
      amount: "10",
      paymentDate: "2026-11-30",
      paymentMethod: "cash",
      reference: "",
      notes: "",
    });
    assert.deepEqual(
      error?.issues.map(({ message }) => message),
      ["Choose an expense.", "The date cannot be before the expense's own date."]
    );
  });
});

describe("a vendor's statement", () => {
  const statement: VendorStatement = {
    statement_number: "VST-0001-20261217",
    currency: "USD",
    period_start: "2026-01-01",
    period_end: "2026-12-17",
    summary: {
      opening_balance: "10.00",
      invoiced_amount: "100.00",
      amount_paid: "40.00",
      balance_due: "70.00",
    },
    transactions: [
      {
        date: "2026-01-01",
        description: "Opening balance",
        source_type: "opening_balance",
        amount: "0.00",
        payment: "0.00",
        balance: "10.00",
      },
      {
        date: "2026-02-01",
        description: "EXP-0001",
        source_type: "expense",
        source_id: "e1",
        reference: "EXP-0001",
        detail: "Servers",
        amount: "100.00",
        payment: "0.00",
        balance: "110.00",
        expense_id: "e1",
        expense_reference: "EXP-0001",
      },
      {
        date: "2026-02-03",
        description: "VP-0001",
        source_type: "expense_payment",
        source_id: "p1",
        reference: "VP-0001",
        amount: "0.00",
        payment: "40.00",
        balance: "70.00",
        expense_id: "e1",
        expense_reference: "EXP-0001",
      },
    ],
    outstanding_expenses: [
      {
        expense_id: "e1",
        expense_reference: "EXP-0001",
        expense_date: "2026-02-01",
        due_date: "2026-03-01",
        total: "100.00",
        paid: "40.00",
        balance: "60.00",
        days_overdue: 291,
      },
    ],
    outstanding_total: "70.00",
    vendor_credit: "0.00",
    ageing: {
      current: "0.00",
      days_1_30: "0.00",
      days_31_60: "0.00",
      days_61_90: "0.00",
      over_90: "70.00",
    },
    overdue_amount: "70.00",
    reconciled: true,
  };

  it("is one account, with every figure as the API wrote it", () => {
    const { accounts, number } = vendorStatementData(statement);
    assert.equal(number, "VST-0001-20261217");
    assert.equal(accounts.length, 1);
    const [account] = accounts;
    assert.equal(account?.currency, "USD");
    assert.equal(account?.opening, "10.00");
    assert.equal(account?.charged, "100.00");
    assert.equal(account?.paid, "40.00");
    assert.equal(account?.closing, "70.00");
    assert.equal(account?.overdue, "70.00");
  });

  it("tells expenses from payments, and links both to the expense", () => {
    const entries = vendorStatementData(statement).accounts[0]?.entries ?? [];
    assert.deepEqual(
      entries.map(({ reference, charge, payment }) => [
        reference,
        charge,
        payment,
      ]),
      [
        ["EXP-0001", "100.00", null],
        ["VP-0001", null, "40.00"],
      ]
    );
    assert.ok(entries.every(({ document }) => document?.id === "e1"));
  });
});
