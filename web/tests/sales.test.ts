import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  customerChanges,
  customerField,
  customerSchema,
  customerToForm,
  newCustomer,
  termDays,
  toNewCustomer,
} from "../src/lib/customers/form.ts";
import { billingSchema, billingToForm } from "../src/lib/customers/profile.ts";
import {
  documentBody,
  documentField,
  documentSchema,
  documentToForm,
  isBlankLine,
  newDocument,
  newLine,
  toCalculation,
  type DocumentForm,
} from "../src/lib/documents/form.ts";
import { startingTax, taxOptions } from "../src/lib/documents/tax.ts";
import { amountsOf, countOf } from "../src/lib/documents/totals.ts";
import { addDays } from "../src/lib/formats.ts";
import { camelPath } from "../src/lib/forms.ts";
import { paymentSchema } from "../src/lib/payments.ts";
import { isNegative, isZero, subtractAmounts } from "../src/lib/numbers.ts";

const schema = documentSchema({
  missingParty: "Choose a customer.",
  dueTooEarly: "Too early.",
});

const form = (changes: Partial<DocumentForm> = {}): DocumentForm => ({
  ...newDocument({
    today: "2026-12-16",
    days: 30,
    terms: null,
    currency: "KES",
    tax: "vat_16",
  }),
  partyId: "made-up-customer",
  lines: [
    {
      ...newLine("vat_16"),
      itemName: " Consulting ",
      quantity: "2",
      unitPrice: "1,250.50",
    },
  ],
  ...changes,
});

const problems = (input: DocumentForm): Record<string, string> =>
  Object.fromEntries(
    (schema.safeParse(input).error?.issues ?? []).map((issue) => [
      issue.path.join("."),
      issue.message,
    ])
  );

describe("amounts", () => {
  it("are subtracted exactly, however large", () => {
    assert.equal(subtractAmounts("0.30", "0.10"), "0.20");
    assert.equal(subtractAmounts("100", "100.05"), "-0.05");
    assert.equal(subtractAmounts("0", "-74.55"), "74.55");
    assert.equal(
      subtractAmounts("90071992547409931.10", "0.01"),
      "90071992547409931.09"
    );
  });

  it("know zero and below", () => {
    assert.ok(isZero("0.00") && isZero("-0.00") && !isZero("0.01"));
    assert.ok(isNegative("-0.01") && !isNegative("0.00") && !isNegative("5"));
  });

  it("stay apart by currency", () => {
    const totals = [
      { currency: "KES", owed: "10.00", owed_count: 2 },
      { currency: "USD", owed: "0.00", owed_count: 0 },
      { currency: "EUR", owed: "5.00", owed_count: 1 },
    ];
    assert.deepEqual(amountsOf(totals, "owed"), [
      { currency: "KES", amount: "10.00" },
      { currency: "EUR", amount: "5.00" },
    ]);
    assert.equal(countOf(totals, "owed_count"), 3);
  });
});

describe("addDays", () => {
  it("crosses months, years and leap days", () => {
    assert.equal(addDays("2026-12-16", 30), "2027-01-15");
    assert.equal(addDays("2028-02-28", 1), "2028-02-29");
  });

  it("leaves what is not a date alone", () => {
    assert.equal(addDays("", 30), "");
  });
});

describe("the document form", () => {
  it("starts with the organisation's dates", () => {
    const { date, dueDate } = form();
    assert.deepEqual([date, dueDate], ["2026-12-16", "2027-01-15"]);
  });

  it("asks for what is missing, beside its field", () => {
    const missing = problems(form({ partyId: "", lines: [newLine("vat_16")] }));
    assert.deepEqual(Object.keys(missing).sort(), [
      "lines.0.itemName",
      "lines.0.unitPrice",
      "partyId",
    ]);
  });

  it("refuses a due date before the date, and a discount above 100%", () => {
    assert.equal(
      problems(form({ dueDate: "2026-12-15" })).dueDate,
      "Too early."
    );
    assert.ok(problems(form({ discount: "101" })).discount);
    assert.deepEqual(
      problems(form({ discount: "101", discountType: "amount" })),
      {}
    );
  });

  it("sends amounts as text and says that VAT is per line", () => {
    const body = documentBody(schema.parse(form()), null);
    assert.deepEqual(body.lineItems, [
      {
        itemName: "Consulting",
        description: "",
        quantity: "2",
        unitPrice: "1250.50",
        taxType: "vat_16",
        productId: null,
      },
    ]);
    assert.equal(body.vatEnabled, false);
    assert.equal(body.vatRate, null);
  });

  it("sends what was cleared as null", () => {
    const body = documentBody(
      schema.parse(form({ notes: " ", discount: "0" })),
      null
    );
    assert.equal(body.notes, null);
    assert.deepEqual(
      [body.discountType, body.discountAmount, body.discountPercentage],
      [null, null, null]
    );
  });

  it("keeps the discount and VAT of a saved document", () => {
    const opened = documentToForm(
      {
        currency: "USD",
        discount_type: "amount",
        discount_amount: "50.00",
        vat_enabled: true,
        vat_rate: "0.16",
        line_items: [
          {
            item_name: "Audit",
            description: "",
            quantity: "1.00",
            unit_price: "900.00",
            tax_type: "no_tax",
          },
        ],
      },
      { partyId: "x", date: "2026-12-01", dueDate: "2026-12-31", reference: "" }
    );
    const body = documentBody(schema.parse(opened), "0.16");
    assert.equal(body.discountType, "amount");
    assert.equal(Number(body.discountAmount), 50);
    assert.deepEqual([body.vatEnabled, body.vatRate], [true, "0.16"]);
  });

  it("puts the API's errors beside its own fields", () => {
    assert.equal(documentField("line_items.0.unit_price"), "lines.0.unitPrice");
    assert.equal(documentField("lineItems[2].itemName"), "lines.2.itemName");
    assert.equal(documentField("customer_id"), "partyId");
    assert.equal(documentField("discountPercentage"), "discount");
    assert.equal(camelPath("payment_date"), "paymentDate");
  });

  it("knows a line nobody typed in", () => {
    assert.ok(isBlankLine(newLine("vat_16")));
    assert.ok(!isBlankLine({ ...newLine("vat_16"), unitPrice: "5" }));
  });
});

describe("toCalculation", () => {
  it("leaves out lines that are not finished, and remembers places", () => {
    const [line = newLine("vat_16")] = form().lines;
    const found = toCalculation(
      form({ lines: [newLine("vat_16"), line, { ...line, unitPrice: "abc" }] }),
      null
    );
    assert.deepEqual(found?.places, [1]);
    assert.equal(found?.lines[0]?.unitPrice, "1250.50");
  });

  it("asks nothing without a finished line", () => {
    assert.equal(
      toCalculation(form({ lines: [newLine("vat_16")] }), null),
      null
    );
  });

  it("leaves out a discount that is not a number yet", () => {
    assert.equal(
      toCalculation(form({ discount: "1x" }), null)?.query.discount_type,
      undefined
    );
    assert.equal(
      toCalculation(form({ discount: "10" }), null)?.query.discount_percentage,
      "10"
    );
  });
});

describe("tax", () => {
  it("starts with the customer's treatment, then the currency", () => {
    assert.equal(startingTax("KES"), "vat_16");
    assert.equal(startingTax("USD"), "vat_0");
    assert.equal(startingTax("KES", "Exempt"), "exempt");
    assert.equal(startingTax("USD", "VAT 16%"), "vat_16");
  });

  it("offers fuel rates only on their dates, but keeps a saved one", () => {
    const on = (date: string, current?: string) =>
      taxOptions(date, current).map(({ value }) => value);
    assert.ok(!on("2026-12-16").includes("petroleum_vat_8"));
    assert.ok(on("2026-05-01").includes("petroleum_vat_8"));
    assert.ok(on("2026-12-16", "petroleum_vat_8").includes("petroleum_vat_8"));
  });
});

describe("the customer form", () => {
  const business = { ...newCustomer("KES"), companyName: "Made-up Ltd" };

  it("needs a company name, or a person's name and phone", () => {
    const fields = (input: typeof business) =>
      (customerSchema.safeParse(input).error?.issues ?? []).map(({ path }) =>
        path.join(".")
      );
    assert.deepEqual(fields(business), []);
    assert.deepEqual(fields({ ...business, companyName: " " }), [
      "companyName",
    ]);
    assert.deepEqual(fields({ ...business, customerType: "individual" }), [
      "firstName",
      "lastName",
      "phone",
    ]);
    assert.deepEqual(fields({ ...business, email: "not an address" }), [
      "email",
    ]);
  });

  it("leaves the terms to Settings unless one is chosen", () => {
    const values = (paymentTermsDays: string) =>
      toNewCustomer(customerSchema.parse({ ...business, paymentTermsDays }));
    assert.equal(values("").paymentTermsDays, null);
    assert.equal(values("0").paymentTermsDays, 0);
    assert.deepEqual([termDays("On receipt"), termDays("45 days")], [0, 45]);
  });

  it("sends only what changed, and null for what was cleared", () => {
    const opened = { ...business, city: "Nairobi", website: "example.com" };
    const values = customerSchema.parse({
      ...opened,
      city: "",
      phone: "+254700000000",
    });
    assert.deepEqual(customerChanges(opened, values), {
      city: null,
      phone: "+254700000000",
    });
    assert.deepEqual(customerChanges(opened, customerSchema.parse(opened)), {});
  });

  it("opens a saved customer without nulls", () => {
    const opened = customerToForm({
      customer_type: "business",
      currency: "USD",
      company_name: "Made-up Ltd",
      email: null,
    } as Parameters<typeof customerToForm>[0]);
    assert.ok(
      Object.values(opened).every((value) => typeof value === "string")
    );
  });

  it("puts a taken name beside the name that is asked for", () => {
    assert.equal(customerField("business")("name"), "companyName");
    assert.equal(customerField("individual")("name"), "firstName");
    assert.equal(customerField("business")("vat_number"), "vatNumber");
  });
});

describe("the billing profile form", () => {
  it("opens a saved profile and refuses terms it does not know", () => {
    const saved = {
      payment_terms: "14 days",
      tax_treatment: "VAT 16%",
      credit_limit: "10000.00",
    };
    assert.deepEqual(billingSchema.parse(billingToForm(saved)), {
      paymentTerms: "14 days",
      taxTreatment: "VAT 16%",
      creditLimit: "10000",
    });
    const odd = billingToForm({ ...saved, payment_terms: "3 days" });
    assert.ok(!billingSchema.safeParse(odd).success);
  });
});

describe("the payment form", () => {
  const payment = {
    documentId: "made-up-invoice",
    amount: "100",
    paymentDate: "2026-12-16",
    paymentMethod: "bank_transfer" as const,
    reference: "REF",
    notes: "",
  };
  const wrong = (changes: object) =>
    (
      paymentSchema("invoice", "2026-12-01", "2026-12-16").safeParse({
        ...payment,
        ...changes,
      }).error?.issues ?? []
    ).map(({ path }) => path.join("."));

  it("accepts a date from the invoice's own until today", () => {
    assert.deepEqual(wrong({}), []);
    assert.deepEqual(wrong({ paymentDate: "2026-12-01" }), []);
    assert.deepEqual(wrong({ paymentDate: "2026-11-30" }), ["paymentDate"]);
    assert.deepEqual(wrong({ paymentDate: "2026-12-17" }), ["paymentDate"]);
  });

  it("needs a reference except for cash, and more than nothing", () => {
    assert.deepEqual(wrong({ reference: " " }), ["reference"]);
    assert.deepEqual(wrong({ reference: "", paymentMethod: "cash" }), []);
    assert.deepEqual(wrong({ amount: "0" }), ["amount"]);
  });
});
