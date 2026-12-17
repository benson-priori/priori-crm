import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import { cn } from "../src/lib/cn.ts";
import { errorMessage, isCancelled, toApiError } from "../src/lib/errors.ts";
import { responseFilename } from "../src/lib/files.ts";
import {
  daysBetween,
  formatDate,
  formatDateTime,
  formatMoney,
  initials,
  plural,
  setFormats,
  type Formats,
} from "../src/lib/formats.ts";
import { apiUrl } from "../src/lib/http.ts";
import { newPassword } from "../src/lib/password.ts";
import { linkedOrganisation, safePath } from "../src/lib/redirects.ts";
import { hasRole, toRole } from "../src/lib/roles.ts";
import { readSignIn } from "../src/lib/sign-in.ts";

describe("safePath", () => {
  it("follows paths inside the app", () => {
    for (const path of ["/", "/invoices?status=paid#top", "/desk/quotes/1"]) {
      assert.equal(safePath(path), path);
    }
  });

  it("refuses every way out of the app", () => {
    const ways = [
      "https://evil.example",
      "//evil.example",
      "/\\evil.example",
      "/\t/evil.example",
      "/..//evil.example",
      "/.//evil.example",
      "javascript:alert(1)",
      "invoices",
      "",
      null,
      undefined,
      { toString: () => "/x" },
    ];
    for (const way of ways) assert.equal(safePath(way), "/", String(way));
  });
});

describe("sign-in state", () => {
  it("checks everything it reads back", () => {
    assert.deepEqual(
      readSignIn({ from: "//evil.example", email: 5, remember: "yes" }),
      { from: "/", organisation: null, email: "", remember: false }
    );
    assert.deepEqual(readSignIn(null), readSignIn({}));
  });

  it("finds the organisation in the link that was followed", () => {
    assert.equal(readSignIn({}, "?org=acme").organisation, "acme");
    assert.equal(
      readSignIn({ from: "/invoices/1?org=acme" }).organisation,
      "acme"
    );
    assert.equal(linkedOrganisation("?org=<script>"), null);
  });
});

describe("errors", () => {
  const answer = (body: unknown, status = 422) =>
    toApiError(new Response(JSON.stringify(body), { status }));

  it("gives each field its own message", async () => {
    const error = await answer({
      error: "Validation failed",
      error_code: "VALIDATION_ERROR",
      details: {
        errors: [
          { field: "email", message: "Not an email." },
          { field: "taxPin", message: "Too long." },
        ],
      },
    });
    assert.equal(error.code, "VALIDATION_ERROR");
    assert.deepEqual(error.fieldErrors, {
      email: "Not an email.",
      taxPin: "Too long.",
    });
  });

  it("never shows what it does not recognise", async () => {
    const page = new Response("<h1>Traceback: secret</h1>", { status: 502 });
    const unexpected = "Something went wrong. Please try again.";
    assert.equal((await toApiError(page)).message, unexpected);
    assert.equal(errorMessage(new TypeError("x is undefined")), unexpected);
  });

  it("stays silent about cancelled requests", () => {
    assert.ok(isCancelled(new DOMException("", "AbortError")));
    assert.ok(!isCancelled(new Error("AbortError")));
  });
});

describe("formats", () => {
  afterEach(() => setFormats(null));
  const use = (changes: Partial<Formats>) =>
    setFormats({
      locale: "en-KE",
      timeZone: "Africa/Nairobi",
      dateStyle: "default",
      currencyDisplay: "default",
      clock: "24h",
      ...changes,
    });

  it("writes an amount with its own currency", () => {
    assert.equal(formatMoney("1250000.5", "KES"), "Ksh 1,250,000.50");
    assert.equal(formatMoney("840", "USD"), "USD 840.00");
    use({ currencyDisplay: "symbol" });
    assert.equal(formatMoney("840", "USD"), "$ 840.00");
    use({ currencyDisplay: "code" });
    assert.equal(formatMoney("1", "KES"), "KES 1.00");
  });

  it("writes dates the way the organisation chose", () => {
    assert.equal(formatDate("2026-09-05"), "5 Sep 2026");
    use({ dateStyle: "numeric" });
    assert.equal(formatDate("2026-09-05"), "05/09/2026");
    use({ dateStyle: "iso" });
    assert.equal(formatDate("2026-09-05"), "2026-09-05");
    use({ dateStyle: "month_day_year" });
    assert.equal(formatDate("2026-09-05"), "Sep 05, 2026");
  });

  it("puts a moment on the day it is in the screen's time zone", () => {
    use({});
    assert.equal(formatDateTime("2026-12-16T22:30:00Z"), "17 Dec 2026, 01:30");
    use({ timeZone: "America/New_York" });
    assert.equal(formatDate("2026-12-17T02:00:00Z"), "16 Dec 2026");
  });

  it("falls back from a locale that does not exist", () => {
    use({ locale: "not a locale" });
    assert.equal(formatMoney("1000", "KES"), "Ksh 1,000.00");
  });

  it("counts whole days", () => {
    assert.equal(daysBetween("2026-12-16", "2026-12-20"), 4);
    assert.equal(daysBetween("2026-12-16", "2026-12-01"), -15);
    assert.equal(plural(1, "day"), "1 day");
    assert.equal(plural(1200, "day"), "1,200 days");
    assert.equal(initials(" acme trading  ltd "), "AT");
  });
});

it("builds an address, leaving out what is empty", () => {
  assert.equal(
    apiUrl("invoices", { page: 1, search: "", status: ["sent", "paid"], q: null }),
    "/api/v1/invoices?page=1&status=sent&status=paid"
  );
  assert.equal(apiUrl("//evil.example/x"), "/api/v1/evil.example/x");
});

it("takes only the name from a file name header", () => {
  assert.equal(responseFilename('attachment; filename="INV-1.pdf"'), "INV-1.pdf");
  assert.equal(
    responseFilename("attachment; filename=x; filename*=UTF-8''..%2F..%2FR%C3%A9.pdf"),
    "Ré.pdf"
  );
  assert.equal(responseFilename(null), undefined);
});

it("gives an unknown role the least", () => {
  assert.equal(toRole("Superuser"), "member");
  assert.equal(toRole("constructor"), "member");
  assert.ok(hasRole("admin", "manager"));
  assert.ok(!hasRole("member", "manager"));
});

it("asks for the password the API asks for", () => {
  assert.ok(newPassword.safeParse("abcdefg1").success);
  for (const weak of ["abc1", "abcdefgh", "12345678", `a1${"x".repeat(127)}`]) {
    assert.ok(!newPassword.safeParse(weak).success, weak);
  }
});

it("joins class names", () => {
  assert.equal(cn("a", false, undefined, "b"), "a b");
});
