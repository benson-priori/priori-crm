import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { inMenuOrder } from "../src/lib/modules.ts";
import {
  describeEvent,
  isOperatorPath,
  newOrganisationSchema,
  suggestSlug,
} from "../src/lib/platform.ts";

describe("the operator's pages", () => {
  it("knows its own addresses", () => {
    assert.equal(isOperatorPath("/operator"), true);
    assert.equal(isOperatorPath("/operator/history"), true);
    assert.equal(isOperatorPath("/operators"), false);
    assert.equal(isOperatorPath("/"), false);
  });
});

describe("the short name of an organisation", () => {
  it("is made from its name", () => {
    assert.equal(suggestSlug("Acme Trading Ltd."), "acme-trading-ltd");
    assert.equal(suggestSlug("  Café & Co  "), "cafe-co");
    assert.equal(suggestSlug("!!"), "");
  });

  it("is one the form and the API accept, however long the name", () => {
    const slug = suggestSlug(`${"a".repeat(39)} limited`);
    assert.equal(slug, "a".repeat(39));
    assert.equal(newOrganisationSchema.shape.slug.safeParse(slug).success, true);
  });

  it("refuses what the API refuses", () => {
    for (const slug of ["a", "-acme", "acme-", "ac me", "a".repeat(41)]) {
      const { success } = newOrganisationSchema.shape.slug.safeParse(slug);
      assert.equal(success, false, slug);
    }
  });
});

describe("the modules", () => {
  it("are in the order of the menus, and a new one is last", () => {
    const keys = ["deals", "brand_new", "sales_desk", "customers"];
    assert.deepEqual(
      inMenuOrder(keys.map((moduleKey) => ({ moduleKey }))).map(
        ({ moduleKey }) => moduleKey
      ),
      ["customers", "sales_desk", "deals", "brand_new"]
    );
  });
});

describe("the history of the platform", () => {
  it("names the module that was switched", () => {
    assert.deepEqual(
      describeEvent({
        action: "module_disabled",
        entityType: "owner_module_setting",
        before: { module_key: "sales_desk", enabled: true },
        after: { module_key: "sales_desk", enabled: false },
      }),
      { what: "Module turned off", detail: "Sales Desk" }
    );
  });

  it("tells what changed in an organisation", () => {
    assert.deepEqual(
      describeEvent({
        action: "organisation.updated",
        entityType: "organisation",
        before: { name: "Acme", slug: "acme", status: "active" },
        after: { name: "Acme Ltd", slug: "acme", status: "active" },
      }),
      { what: "Organisation updated", detail: "Name: Acme → Acme Ltd" }
    );
  });

  it("leaves out what is in an organisation's records", () => {
    const event = describeEvent({
      action: "payment_recorded",
      entityType: "invoice",
      before: { paid: "0.00" },
      after: { paid: "5800.00" },
    });
    assert.deepEqual(event, { what: "Payment recorded", detail: "Invoice" });
  });
});
