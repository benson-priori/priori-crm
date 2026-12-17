import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { monthEnd } from "../src/lib/days.ts";
import {
  companySchema,
  companyToForm,
  newCompany,
} from "../src/lib/sales-desk/company-form.ts";
import {
  activitySchema,
  dealChanges,
  dealSchema,
  dealToForm,
  lostSchema,
  newActivity,
  newDeal,
  toActivity,
} from "../src/lib/sales-desk/deal-form.ts";
import { dealLook } from "../src/lib/sales-desk/deals.ts";
import { moved } from "../src/lib/sales-desk/order.ts";
import {
  productSchema,
  productToForm,
  toProduct,
} from "../src/lib/sales-desk/product-form.ts";
import {
  newOnboarding,
  startSchema,
} from "../src/lib/sales-desk/onboarding-form.ts";
import { withOwner } from "../src/lib/sales-desk/people.ts";
import {
  newPlanned,
  plannedSchema,
} from "../src/lib/sales-desk/planned-form.ts";
import {
  newSalesLine,
  newSalesQuote,
  salesQuoteSchema,
  salesQuoteToForm,
  toPreview,
  toSalesQuote,
} from "../src/lib/sales-desk/quote-form.ts";
import type { Schema } from "../src/lib/schema.ts";

describe("the product form", () => {
  const typed = {
    ...productToForm(undefined, ["KES", "USD", "EUR"]),
    name: "Premium",
    usdPrice: "22",
  };

  it("has a fixed price for each currency but the list one", () => {
    assert.deepEqual(typed.prices, { KES: "", EUR: "" });
  });

  it("leaves a currency without a price to the rate", () => {
    const sent = toProduct(
      productSchema.parse({ ...typed, prices: { KES: "2,860.50", EUR: "" } })
    );
    assert.deepEqual(sent.prices, [{ currency: "KES", price: "2860.50" }]);
    assert.equal(sent.usdPrice, "22");
    assert.equal(sent.category, "Other");
    assert.equal(sent.description, null);
  });

  it("opens with what is fixed, not with what is converted", () => {
    const product = {
      name: "Premium",
      category: "Microsoft 365",
      kind: "seat",
      usd_price: "22.00",
      price_list: [
        { currency: "KES", price: "2860.00", fixed: true },
        { currency: "USD", price: "22.00", fixed: false },
        { currency: "EUR", price: "20.35", fixed: false },
      ],
    } as Schema<"ProductResponse">;
    const form = productToForm(product, ["KES", "USD", "EUR"]);
    assert.deepEqual(form.prices, { KES: "2860", EUR: "" });
  });

  it("refuses a price that is nothing", () => {
    for (const usdPrice of ["", "0", "-1", "1.005", "free"]) {
      assert.equal(
        productSchema.safeParse({ ...typed, usdPrice }).success,
        false,
        usdPrice
      );
    }
    assert.equal(
      productSchema.safeParse({ ...typed, prices: { KES: "0" } }).success,
      false
    );
  });
});

describe("the company form", () => {
  it("needs a name, and sends what is empty as null", () => {
    const empty = newCompany("KES", "");
    assert.equal(companySchema.safeParse(empty).success, false);
    const values = companySchema.parse({ ...empty, name: " Example Ltd " });
    assert.equal(values.name, "Example Ltd");
    assert.equal(values.email, null);
    assert.equal(values.ownerId, null);
    assert.equal(values.currency, "KES");
  });

  it("opens with nobody when a company has no owner", () => {
    const company = { name: "Example Ltd", currency: "USD", owner: null };
    const form = companyToForm(company as Schema<"CompanyResponse">);
    assert.equal(form.ownerId, "");
    assert.equal(form.city, "");
  });
});

describe("the deal form", () => {
  const start = newDeal("2026-12-17", { currency: "KES", ownerId: "rep" });
  const typed = { ...start, companyId: "company", name: "Premium" };

  it("needs a company and a name, and a value can come later", () => {
    assert.equal(dealSchema.safeParse(start).success, false);
    const values = dealSchema.parse(typed);
    assert.equal(values.value, "0");
    assert.equal(values.expectedClose, "2027-01-16");
    assert.equal(values.probability, null);
    assert.equal(values.followUp, null);
  });

  it("takes a chance from 0 to 100", () => {
    for (const [probability, fine] of [
      ["0", true],
      ["100", true],
      ["101", false],
      ["-1", false],
      ["12.5", false],
    ] as const) {
      const { success } = dealSchema.safeParse({ ...typed, probability });
      assert.equal(success, fine, probability);
    }
  });

  it("sends only what changed, and never the follow-up", () => {
    const opened = dealToForm({
      company: { id: "company" },
      owner: { id: "rep" },
      name: "Premium",
      value: "1200.00",
      currency: "KES",
      expected_close: "2027-01-16",
      stage: "activation",
      probability_override: 0,
      description: null,
    } as Schema<"DealResponse">);
    assert.equal(opened.probability, "0");
    const same = dealSchema.parse({ ...opened, value: "1,200" });
    assert.deepEqual(dealChanges(opened, same), {});
    const changed = dealSchema.parse({ ...opened, probability: "", name: "E5" });
    assert.deepEqual(dealChanges(opened, changed), {
      name: "E5",
      probability: null,
    });
  });
});

describe("logging an activity", () => {
  const log = (next: "keep" | "plan" | "none", date = "") =>
    activitySchema.safeParse({
      ...newActivity("2026-12-17"),
      note: "Called",
      next,
      followUp: { date, type: "email", note: "" },
    });

  it("keeps, replaces or removes what is planned", () => {
    const keep = log("keep");
    assert.ok(keep.success);
    assert.equal("followUp" in toActivity(keep.data), false);
    const none = log("none");
    assert.ok(none.success);
    assert.equal(toActivity(none.data).followUp, null);
    const plan = log("plan", "2026-12-20");
    assert.ok(plan.success);
    assert.deepEqual(toActivity(plan.data).followUp, {
      date: "2026-12-20",
      type: "email",
      note: null,
    });
  });

  it("needs a date to plan the next one", () => {
    assert.equal(log("plan").success, false);
  });

  it("starts from the follow-up that is done", () => {
    const form = newActivity("2026-12-17", {
      date: "2026-12-17",
      type: "meeting",
      note: "Show the pilot",
      overdue: false,
    });
    assert.equal(form.type, "meeting");
    assert.equal(form.note, "Show the pilot");
    assert.equal(form.next, "none");
  });
});

describe("where a deal stands", () => {
  it("is its stage until it is closed or parked", () => {
    const stage = "proposal_quote";
    assert.equal(dealLook({ status: "open", stage }).label, "Proposal & quote");
    assert.equal(dealLook({ status: "won", stage }).label, "Won");
    assert.equal(dealLook({ status: "parked", stage }).label, "Parked");
  });

  it("is lost only for a reason", () => {
    assert.equal(lostSchema.safeParse({ reason: "", note: "" }).success, false);
  });
});

describe("the quote form", () => {
  const start = newSalesQuote({
    dealId: "deal",
    currency: "KES",
    validUntil: "2027-01-16",
  });
  const seats = { ...newSalesLine(), productId: "seats", quantity: "40" };
  const service = {
    ...newSalesLine(),
    productId: "move",
    kind: "service" as const,
    discount: "10",
  };

  it("needs a product on each line", () => {
    assert.equal(salesQuoteSchema.safeParse(start).success, false);
    const ok = salesQuoteSchema.safeParse({ ...start, lines: [seats] });
    assert.equal(ok.success, true);
    const none = salesQuoteSchema.safeParse({ ...start, lines: [] });
    assert.equal(none.success, false);
  });

  it("takes whole users and at most the whole price off", () => {
    for (const wrong of [
      { quantity: "0" },
      { quantity: "1.5" },
      { discount: "101" },
      { discount: "-1" },
    ]) {
      const lines = [{ ...seats, ...wrong }];
      assert.equal(
        salesQuoteSchema.safeParse({ ...start, lines }).success,
        false,
        JSON.stringify(wrong)
      );
    }
  });

  it("charges a service once, and leaves the deal out", () => {
    const sent = toSalesQuote(
      salesQuoteSchema.parse({ ...start, lines: [seats, service] })
    );
    assert.deepEqual(
      sent.lines.map(({ billing, discountPct }) => [billing, discountPct]),
      [
        ["annual", "0"],
        ["once", "10"],
      ]
    );
    assert.equal("dealId" in sent, false);
  });

  it("asks for a price only of the lines that are whole", () => {
    const { body, places } = toPreview(
      { currency: "USD", lines: [newSalesLine(), seats, service] },
      "quote"
    );
    assert.deepEqual(places, [1, 2]);
    assert.equal(body.lines.length, 2);
    assert.equal(body.quoteId, "quote");
  });

  it("opens a saved draft as it was written", () => {
    const form = salesQuoteToForm({
      deal: { id: "deal" },
      currency: "KES",
      valid_until: "2027-01-16",
      notes: null,
      lines: [
        {
          product_id: "seats",
          product_name: "Premium",
          kind: "seat",
          billing: "monthly",
          quantity: 40,
          discount_pct: "0.00",
        },
      ],
    } as Schema<"SalesQuoteResponse">);
    assert.equal(form.lines[0]?.discount, "");
    const sent = toSalesQuote(salesQuoteSchema.parse(form));
    assert.equal(sent.lines[0]?.billing, "monthly");
    assert.equal(sent.lines[0]?.quantity, 40);
  });
});

describe("the onboarding form", () => {
  const start = newOnboarding("2026-12-17", {
    companyId: "company",
    ownerId: "rep",
  });

  it("goes live about a month later, and never before it starts", () => {
    assert.equal(start.targetOn, "2027-01-16");
    assert.equal(startSchema.safeParse(start).success, true);
    const early = { ...start, targetOn: "2026-12-16" };
    assert.equal(startSchema.safeParse(early).success, false);
  });
});

describe("a planned deal", () => {
  it("needs a title, and can do without a value", () => {
    const start = newPlanned("2026-12-17", {
      companyId: "company",
      ownerId: "rep",
    });
    assert.equal(plannedSchema.safeParse(start).success, false);
    const values = plannedSchema.parse({ ...start, title: "Copilot" });
    assert.equal(values.estValue, null);
    assert.equal(values.why, null);
  });
});

describe("who can own it", () => {
  const people = [{ value: "ada", label: "Ada" }];

  it("keeps an owner who left the team", () => {
    assert.equal(withOwner(people, { id: "ada", name: "Ada" }), people);
    assert.equal(withOwner(people, null), people);
    assert.deepEqual(withOwner(people, { id: "gone", name: "Gone" })[0], {
      value: "gone",
      label: "Gone",
    });
  });
});

describe("moving an entry", () => {
  it("leaves the others in their order", () => {
    const list = ["a", "b", "c"];
    assert.deepEqual(moved(list, 0, 2), ["b", "c", "a"]);
    assert.deepEqual(moved(list, 2, 1), ["a", "c", "b"]);
    assert.deepEqual(list, ["a", "b", "c"]);
  });
});

describe("a month of the dashboard", () => {
  it("ends on its last day, also in February and December", () => {
    assert.equal(monthEnd("2026-12-01"), "2026-12-31");
    assert.equal(monthEnd("2027-02-01"), "2027-02-28");
    assert.equal(monthEnd("2028-02-01"), "2028-02-29");
  });
});
