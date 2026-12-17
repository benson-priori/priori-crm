import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  companySchema,
  companyToForm,
  newCompany,
} from "../src/lib/sales-desk/company-form.ts";
import { moved } from "../src/lib/sales-desk/order.ts";
import {
  productSchema,
  productToForm,
  toProduct,
} from "../src/lib/sales-desk/product-form.ts";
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

describe("moving an entry", () => {
  it("leaves the others in their order", () => {
    const list = ["a", "b", "c"];
    assert.deepEqual(moved(list, 0, 2), ["b", "c", "a"]);
    assert.deepEqual(moved(list, 2, 1), ["a", "c", "b"]);
    assert.deepEqual(list, ["a", "b", "c"]);
  });
});
