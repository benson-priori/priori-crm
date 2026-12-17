import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import {
  contrastWithWhite,
  documentColour,
  DOCUMENT_COLOUR_PAIRS,
} from "../src/lib/colours.ts";
import { CURRENCY_CODES } from "../src/lib/currencies.ts";
import { ApiError } from "../src/lib/errors.ts";
import { imageProblem } from "../src/lib/images.ts";
import { decimal, parseDecimal, plainDecimal, whole } from "../src/lib/numbers.ts";
import {
  changedFields,
  mergeAmounts,
  readDomains,
  settingsField,
  toFraction,
  toPercent,
} from "../src/lib/settings/changes.ts";
import {
  currenciesSchema,
  currencyEntry,
} from "../src/lib/settings/currency-form.ts";
import { describeValue, listChanges } from "../src/lib/settings/history.ts";
import {
  emailSchema,
  paymentsSchema,
  securitySchema,
} from "../src/lib/settings/schemas.ts";

type Parsed = {
  success: boolean;
  error?: { issues: { path: PropertyKey[] }[] };
};
const problems = (result: Parsed) =>
  result.error?.issues.map(({ path }) => path.join(".")) ?? [];

describe("numbers", () => {
  it("reads what is clearly a number and refuses what is not", () => {
    assert.equal(parseDecimal("1,250.50"), "1250.50");
    assert.equal(parseDecimal(" 12 500 "), "12500");
    assert.equal(parseDecimal("-40"), "-40");
    for (const text of ["12,5", "1e5", "1.2.3", "abc", "", "1,25.0"]) {
      assert.equal(parseDecimal(text), null, text);
    }
  });

  it("drops padding without losing digits", () => {
    assert.equal(plainDecimal("130.500000"), "130.5");
    assert.equal(plainDecimal("130.000000"), "130");
    assert.equal(plainDecimal("1000"), "1000");
  });

  it("keeps decimals as text and within their limits", () => {
    const rate = decimal({ places: 6, positive: true });
    assert.equal(rate.parse("129.123456"), "129.123456");
    for (const text of ["", "0", "-1", "1.1234567"]) {
      assert.equal(rate.safeParse(text).success, false, text);
    }
    assert.equal(whole({ min: 0, max: 365 }).parse("30"), 30);
    assert.equal(whole({ min: 0, max: 365 }).safeParse("30.5").success, false);
  });
});

describe("document colours", () => {
  it("offers only pairs that white text is readable on", () => {
    for (const { name, primary, accent } of DOCUMENT_COLOUR_PAIRS) {
      assert.ok(contrastWithWhite(primary) >= 4.5, name);
      assert.ok(contrastWithWhite(accent) >= 4.5, name);
    }
  });

  it("refuses light colours and what is not a colour", () => {
    assert.equal(documentColour.parse(" #0C4A6E "), "#0c4a6e");
    for (const value of ["#ffff00", "red", "#fff", "url(x)"]) {
      assert.equal(documentColour.safeParse(value).success, false, value);
    }
  });
});

describe("uploaded images", () => {
  const png = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 0]);

  it("goes by the content, not the name or the stated type", async () => {
    assert.equal(await imageProblem(new Blob([png]), 300), null);
    const svg = new Blob(["<svg xmlns='http://www.w3.org/2000/svg'/>"], {
      type: "image/png",
    });
    assert.match((await imageProblem(svg, 300)) ?? "", /PNG, JPEG or WebP/);
  });

  it("refuses what is too large", async () => {
    const large = new Blob([png, new Uint8Array(301 * 1024)]);
    assert.match((await imageProblem(large, 300)) ?? "", /300 KB/);
    assert.equal(await imageProblem(large, 10 * 1024), null);
  });
});

describe("saving settings", () => {
  it("sends only what changed, whatever order fields are in", () => {
    const before = { a: 1, nested: { x: 1, y: 2 }, list: [1, 2] };
    assert.deepEqual(
      changedFields(before, { a: 2, nested: { y: 2, x: 1 }, list: [2, 1] }),
      { a: 2, list: [2, 1] }
    );
  });

  it("finds the form's field for the API's", () => {
    assert.equal(
      settingsField("value.currencies[1].kesRate"),
      "currencies.1.kesRate"
    );
  });

  it("keeps amounts in currencies the form does not show", () => {
    const stored = { KES: "10.00", EUR: "5.00", USD: "1.00" };
    assert.deepEqual(mergeAmounts(stored, { KES: "20", USD: null }), {
      KES: "20.00",
      EUR: "5.00",
    });
    assert.deepEqual(mergeAmounts(stored, { USD: null, GBP: null }, "0"), {
      KES: "10.00",
      EUR: "5.00",
      USD: "0.00",
    });
  });

  it("turns chances into percent and back", () => {
    assert.equal(toPercent("0.1500"), "15");
    assert.equal(toPercent("0.29"), "29");
    assert.equal(toFraction("12.5"), "0.125");
  });

  it("puts a refusal without a field beside the one it is about", () => {
    const error = new ApiError("Taken", 409, { code: "CONFLICT" }).about("name");
    assert.equal(error.status, 409);
    assert.equal(error.code, "CONFLICT");
    assert.deepEqual(error.fieldErrors, { name: "Taken" });
  });
});

describe("settings forms", () => {
  const bank = {
    on: true,
    accountName: "Example Ltd",
    accountNumber: "0123456789",
    currency: "KES",
    bankName: "Example Bank",
    branch: "",
    swiftCode: "",
  };
  const mpesa = { on: true, paybill: "12", account: "ACC", name: "" };

  it("checks payment details only when they are switched on", () => {
    const off = paymentsSchema.parse({ bank, mpesa: { ...mpesa, on: false } });
    assert.equal(off.mpesa, null);
    assert.equal(off.bank?.accountNumber, "0123456789");
    assert.equal(off.bank?.branch, null);
    assert.deepEqual(problems(paymentsSchema.safeParse({ bank, mpesa })), [
      "mpesa.paybill",
    ]);
  });

  const usd = {
    paymentTerms: "net_30",
    taxTreatment: "zero_rated",
    creditLimit: "100.00",
  } as const;
  const entry = (code: string, kesRate: string | null) =>
    currencyEntry({ code, enabled: true, kesRate, billing: null }, usd as never);

  it("needs a rate for an added currency only", () => {
    const result = currenciesSchema.safeParse({
      currencies: [entry("KES", null), entry("USD", null), entry("EUR", null)],
      ratesAsOf: "",
    });
    assert.deepEqual(problems(result), ["currencies.2.kesRate"]);
  });

  it("does not check billing defaults that are not used", () => {
    const result = currenciesSchema.parse({
      currencies: [entry("KES", null), entry("EUR", "150.5")],
      ratesAsOf: "",
    });
    assert.deepEqual(result.currencies[1], {
      code: "EUR",
      enabled: true,
      kesRate: "150.5",
      billing: null,
    });
  });

  it("allows only https links and no markup in email", () => {
    const empty = {
      displayName: "",
      emailSenderName: "",
      supportEmail: "",
      emailFooter: "",
      termsUrl: "",
      privacyUrl: "",
    };
    assert.equal(emailSchema.safeParse(empty).success, true);
    assert.deepEqual(
      problems(
        emailSchema.safeParse({
          ...empty,
          emailSenderName: "a\r\nBcc: b@example.com",
          emailFooter: "<b>hi</b>",
          termsUrl: "javascript:alert(1)",
          privacyUrl: "http://example.com",
        })
      ),
      ["emailSenderName", "emailFooter", "termsUrl", "privacyUrl"]
    );
  });

  it("reads email domains however they are separated", () => {
    assert.deepEqual(readDomains("@Example.com, example.com\nexample.org"), [
      "example.com",
      "example.org",
    ]);
    const result = securitySchema(24).safeParse({
      sessionMaxHours: "25",
      idleTimeoutMinutes: "",
      minPasswordLength: "12",
      invitationDomains: "not a domain",
    });
    assert.deepEqual(problems(result), ["sessionMaxHours", "invitationDomains"]);
  });
});

describe("settings history", () => {
  it("says what changed in words", () => {
    assert.deepEqual(
      listChanges({ kes_per_usd: "129", invoice_message: null }, { kes_per_usd: "130", invoice_message: "Hi" }),
      [
        { field: "kes_per_usd", label: "KES per US dollar", before: "129", after: "130" },
        { field: "invoice_message", label: "Invoice message", before: "Not set", after: "Hi" },
      ]
    );
    assert.equal(describeValue({ on: true, gone: null }), "On: Yes");
    assert.equal(describeValue([]), "None");
    const id = "ab9f16da-66da-49d5-891f-1093f704ec98";
    assert.equal(
      describeValue({ [id]: { KES: "5.00" } }, { [id]: "Ann Example" }),
      "Ann Example: (KES: 5.00)"
    );
  });
});

describe("currencies", () => {
  it("are the ones the API accepts", () => {
    const source = readFileSync(
      new URL("../../api/app/constants/currencies.py", import.meta.url),
      "utf8"
    );
    const codes = [...source.matchAll(/"([A-Z]{3})",/g)].map(([, code]) => code);
    assert.deepEqual([...CURRENCY_CODES], codes);
  });
});
