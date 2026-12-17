import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  choiceProblem,
  choiceQuery,
  readChoice,
  START,
  writeChoice,
  type StatementChoice,
} from "../src/lib/statements/choice.ts";
import {
  customerStatementData,
  type CustomerStatement,
} from "../src/lib/statements/customer.ts";

const TODAY = "2026-12-17";
const CURRENCIES = ["KES", "USD"];

const custom = (from: string, to: string): StatementChoice => ({
  ...START,
  range: "custom",
  from,
  to,
});
const read = (address: string) =>
  readChoice(new URLSearchParams(address), CURRENCIES);

describe("the period and currency of a statement", () => {
  it("comes back from the address as it was written", () => {
    for (const choice of [
      START,
      { ...START, range: "this_year" as const },
      { ...START, currency: "USD" },
      { ...custom("2026-01-01", "2026-03-31"), currency: "KES" },
      custom("", "2026-03-31"),
    ]) {
      assert.deepEqual(read(writeChoice(choice).toString()), choice);
    }
    assert.equal(writeChoice(START).toString(), "");
  });

  it("keeps dates only for custom dates", () => {
    const choice = { ...custom("2026-01-01", "2026-03-31"), range: "all" as const };
    assert.equal(writeChoice(choice).toString(), "range=all");
    assert.deepEqual(read("range=all&from=2026-01-01"), { ...START, range: "all" });
  });

  it("ignores what it does not know in an address", () => {
    assert.deepEqual(read("range=forever&currency=EUR"), START);
    assert.deepEqual(read("range=custom&from=yesterday&to=2026-1-1"), custom("", ""));
  });

  it("says why custom dates cannot be used", () => {
    const problem = (from: string, to: string) =>
      choiceProblem(custom(from, to), TODAY);
    assert.equal(problem("2026-01-01", TODAY), null);
    assert.equal(problem(TODAY, TODAY), null);
    assert.match(problem("", TODAY) ?? "", /first and the last day/);
    // "2026" after two of its digits.
    assert.match(problem("0020-01-01", TODAY) ?? "", /first and the last day/);
    assert.match(problem("2026-02-02", "2026-02-01") ?? "", /on or before/);
    assert.match(problem("2026-02-02", "2026-12-18") ?? "", /after today/);
    assert.equal(choiceProblem(START, TODAY), null);
  });

  it("is sent in the API's words", () => {
    assert.deepEqual(choiceQuery(custom("2026-01-01", "2026-03-31")), {
      range: "custom",
      period_start: "2026-01-01",
      period_end: "2026-03-31",
      currency: "",
    });
  });
});

describe("a customer's statement", () => {
  const entry = {
    date: "2026-05-01",
    description: "",
    amount: "0.00",
    payment: "0.00",
    balance: "0.00",
  };
  const statement: CustomerStatement = {
    statement_number: "SOA-0001-20261217",
    period_start: "2026-01-01",
    period_end: TODAY,
    sections: [
      {
        currency: "KES",
        summary: {
          opening_balance: "50.00",
          invoiced_amount: "9007199254740993.01",
          amount_paid: "10.00",
          balance_due: "9007199254741033.01",
        },
        transactions: [
          { ...entry, source_type: "opening_balance", balance: "50.00" },
          {
            ...entry,
            source_type: "invoice",
            reference: "INV-0001",
            detail: "Consulting",
            amount: "9007199254740993.01",
            balance: "9007199254741043.01",
            invoice_id: "i1",
            invoice_number: "INV-0001",
          },
          {
            ...entry,
            source_type: "payment",
            payment: "10.00",
            balance: "9007199254741033.01",
            invoice_id: "i1",
            invoice_number: "INV-0001",
          },
        ],
        outstanding_invoices: [
          {
            invoice_id: "i1",
            invoice_number: "INV-0001",
            invoice_date: "2026-05-01",
            due_date: "2026-05-31",
            total: "60.00",
            paid: "10.00",
            balance: "50.00",
            days_overdue: 200,
          },
        ],
        outstanding_total: "50.00",
        customer_credit: "5.00",
        overdue_amount: "45.00",
        ageing: {
          current: "0.00",
          days_1_30: "0.00",
          days_31_60: "0.00",
          days_61_90: "0.00",
          over_90: "50.00",
        },
        reconciled: false,
        reconciliation_difference: "1.00",
      },
    ],
  };
  const [account] = customerStatementData(statement).accounts;
  assert(account);

  it("leaves the opening balance out of the entries", () => {
    assert.equal(account.opening, "50.00");
    assert.equal(account.entries.length, 2);
  });

  it("tells invoices from payments, and links both to the invoice", () => {
    const [invoice, payment] = account.entries;
    assert.deepEqual([invoice?.charge, invoice?.payment], ["9007199254740993.01", null]);
    assert.deepEqual([payment?.charge, payment?.payment], [null, "10.00"]);
    assert.equal(payment?.reference, "Payment");
    const document = { id: "i1", reference: "INV-0001" };
    assert.deepEqual([invoice?.document, payment?.document], [document, document]);
  });

  it("keeps every figure as the API wrote it", () => {
    assert.equal(account.charged, "9007199254740993.01");
    assert.equal(account.closing, "9007199254741033.01");
    assert.deepEqual(
      [account.openTotal, account.credit, account.overdue, account.reconciled],
      ["50.00", "5.00", "45.00", false]
    );
  });
});
