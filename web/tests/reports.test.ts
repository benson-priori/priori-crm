import assert from "node:assert/strict";
import { test } from "node:test";

import { reportTaxLabel } from "../src/lib/documents/tax.ts";
import { addAmounts } from "../src/lib/numbers.ts";
import { periodDates, periodOf } from "../src/lib/periods.ts";
import { pageAt, withFilters } from "../src/lib/query.ts";
import { AGES, dueDatesOf } from "../src/lib/reports/ageing.ts";
import {
  readReportChoice,
  reportProblem,
  startChoice,
  writeReportChoice,
} from "../src/lib/reports/choice.ts";
import {
  axisTicks,
  bucketLabels,
  changeText,
  shareOf,
} from "../src/lib/reports/figures.ts";
import {
  lineKey,
  lineOf,
  marginText,
  statementLines,
} from "../src/lib/reports/statement.ts";
import { viewOf } from "../src/lib/reports/views.ts";

const CURRENCIES = ["KES", "USD"];
const TODAY = "2026-12-17";
const read = (text: string) =>
  readReportChoice(new URLSearchParams(text), CURRENCIES, "KES");

test("a report starts with this year, the period before and its currency", () => {
  assert.deepEqual(read(""), startChoice("KES"));
  assert.equal(
    writeReportChoice(new URLSearchParams(), startChoice("KES"), "KES").size,
    0
  );
});

test("an address a report does not know gives the start", () => {
  assert.deepEqual(
    read("range=forever&compare=never&currency=XXX&dateFrom=2026-01-01"),
    startChoice("KES")
  );
});

test("a choice survives its address, and other filters stay", () => {
  const choice = {
    range: "custom",
    dateFrom: "2026-02-01",
    dateTo: "2026-02-28",
    compare: "last_year",
    currency: "USD",
  } as const;
  const address = writeReportChoice(
    new URLSearchParams("customerId=7&page=3"),
    choice,
    "KES"
  );
  assert.deepEqual(read(address.toString()), choice);
  assert.equal(address.get("customerId"), "7");
  assert.equal(address.has("page"), false);
});

test("custom dates have to make a period that has begun", () => {
  const problem = (dateFrom: string, dateTo: string) =>
    reportProblem(
      { ...startChoice("KES"), range: "custom", dateFrom, dateTo },
      TODAY
    );
  assert.equal(problem("2026-01-01", TODAY), null);
  assert.ok(problem("", TODAY));
  assert.ok(problem("2026-03-01", "2026-02-01"));
  assert.ok(problem("2026-01-01", "2027-01-01"));
  assert.ok(problem("2015-01-01", TODAY));
  assert.equal(reportProblem(startChoice("KES"), TODAY), null);
});

test("a change says new, nothing, or how much", () => {
  assert.equal(changeText("10", null, null), null);
  assert.equal(changeText("0.00", "0.00", null), null);
  assert.deepEqual(changeText("5.00", "0.00", null), {
    text: "New",
    direction: "up",
  });
  assert.deepEqual(changeText("5.00", "5.00", 0), {
    text: "0%",
    direction: "none",
  });
  assert.deepEqual(changeText("4.00", "5.00", -20.04), {
    text: "20%",
    direction: "down",
  });
});

test("a share has no meaning without a whole", () => {
  assert.equal(shareOf("1", "0.00"), null);
  assert.equal(shareOf("1.00", "3.00"), 33.3);
});

test("an axis ends on a round number above every bar", () => {
  assert.deepEqual(axisTicks(0), [1, 0]);
  assert.deepEqual(axisTicks(630), [800, 600, 400, 200, 0]);
  for (const highest of [1, 7, 99, 1250, 2_100_000, 98_765_432]) {
    const [top = 0] = axisTicks(highest);
    assert.ok(top >= highest && top <= highest * 2, String(highest));
  }
});

test("months name their year only when there are several", () => {
  assert.deepEqual(bucketLabels(["2026-01-01", "2026-02-01"], "month"), [
    "Jan",
    "Feb",
  ]);
  assert.deepEqual(bucketLabels(["2025-12-01", "2026-01-01"], "month"), [
    "Dec 25",
    "Jan 26",
  ]);
  assert.deepEqual(bucketLabels(["2026-01-05"], "week"), ["5 Jan"]);
});

test("every due date is of one age", () => {
  const ages = AGES.map(({ days }) => dueDatesOf(days, TODAY));
  assert.deepEqual(ages[0], { dueDateFrom: TODAY });
  assert.deepEqual(ages[1], {
    dueDateFrom: "2026-11-17",
    dueDateTo: "2026-12-16",
  });
  assert.deepEqual(ages.at(-1), { dueDateTo: "2026-09-17" });
  for (const day of ["2026-12-18", TODAY, "2026-11-16", "2026-09-18", "2020-01-01"]) {
    const matches = ages.filter(
      ({ dueDateFrom = "", dueDateTo = "9999" }) =>
        dueDateFrom <= day && day <= dueDateTo
    );
    assert.equal(matches.length, 1, day);
  }
});

test("a year and its quarters follow the financial year", () => {
  const { dateFrom, dateTo } = periodDates("year", TODAY, 7);
  assert.deepEqual([dateFrom, dateTo], ["2026-07-01", "2027-06-30"]);
  assert.equal(periodOf(dateFrom, dateTo, TODAY, 7), "year");
  assert.deepEqual(periodDates("year", "2026-06-30", 7), {
    dateFrom: "2025-07-01",
    dateTo: "2026-06-30",
  });
  // Quarters from February: the last one ends in January.
  assert.deepEqual(periodDates("quarter", TODAY, 2), {
    dateFrom: "2026-11-01",
    dateTo: "2027-01-31",
  });
});

test("filters change together and go back to the first page", () => {
  const next = withFilters(new URLSearchParams("page=4&a=1&b=2"), {
    a: undefined,
    b: ["3", "", "4"],
    c: "5",
  });
  assert.equal(next.toString(), "b=3&b=4&c=5");
  assert.equal(
    pageAt("/invoices", { statuses: ["sent", "paid"], customerId: undefined }),
    "/invoices?statuses=sent&statuses=paid"
  );
  assert.equal(pageAt("/invoices", {}), "/invoices");
});

test("amounts are added without losing a cent", () => {
  assert.equal(addAmounts([]), "0.00");
  assert.equal(addAmounts(["0.10", "0.20", "-0.35"]), "-0.05");
  assert.equal(
    addAmounts(["90071992547409.91", "0.01"]),
    "90071992547409.92"
  );
});

test("a tax report names older VAT", () => {
  assert.equal(reportTaxLabel("vat_16", "0.1600"), "VAT 16%");
  assert.equal(reportTaxLabel("vat_custom", "0.1400"), "VAT 14% (own rate)");
  assert.match(reportTaxLabel("unreconciled_historical", null), /not known/);
});

test("a view the report does not have is the first one", () => {
  const views = [
    { value: "a", label: "A" },
    { value: "b", label: "B" },
  ];
  assert.equal(viewOf({ filter: () => "b" }, views), "b");
  assert.equal(viewOf({ filter: () => "z" }, views), "a");
  assert.equal(viewOf({ filter: () => undefined }, views), "a");
});

test("a line of a statement is found again by its key", () => {
  const key = lineKey("revenue", "Support: gold");
  assert.deepEqual(lineOf(key), { group: "revenue", line: "Support: gold" });
});

test("a section without lines says so", () => {
  const total = { amount: "0.00" };
  assert.deepEqual(
    statementLines("Cash in", "in", { lines: [], total }, "up").map(
      ({ kind, label }) => [kind, label]
    ),
    [
      ["heading", "Cash in"],
      ["none", "No cash in"],
    ]
  );
  const line = { key: "7", label: "Acme", transaction_count: 2, ...total };
  const [, row] = statementLines("Cash in", "in", { lines: [line], total }, "up");
  assert.deepEqual(row, {
    kind: "line",
    key: "in:7",
    label: "Acme",
    figure: line,
    count: 2,
    good: "up",
  });
});

test("there is no margin without revenue", () => {
  assert.equal(marginText({ percent: null }), undefined);
  assert.equal(marginText({ percent: 12 }), "12.0% margin");
});
