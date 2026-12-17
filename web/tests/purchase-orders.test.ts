import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  attachmentProblem,
  attachmentType,
  fileSize,
} from "../src/lib/attachments.ts";
import {
  documentSchema,
  documentToForm,
  newDocument,
  purchaseBody,
} from "../src/lib/documents/form.ts";
import {
  isUntouched,
  linesToBill,
  linesToReceive,
  orderProgress,
} from "../src/lib/purchase-orders/quantities.ts";
import { receiptSchema } from "../src/lib/purchase-orders/receipt.ts";

const line = (quantity: string, received: string, billed: string) => ({
  quantity,
  quantity_received: received,
  quantity_billed: billed,
});

describe("what is left of an order", () => {
  it("is the whole order to bill until something arrives", () => {
    assert.deepEqual(
      linesToBill([line("10.00", "0.00", "0.00")]).map((l) => l.quantity),
      ["10.00"]
    );
  });

  it("is then only what arrived and is not billed", () => {
    const lines = [line("10.00", "7.00", "4.00"), line("5.00", "0.00", "0.00")];
    assert.deepEqual(
      linesToBill(lines).map((l) => l.quantity),
      ["3.00"]
    );
    assert.equal(linesToReceive(lines).length, 2);
    assert.equal(linesToReceive([line("2.00", "2.00", "0.00")]).length, 0);
  });

  it("can be cancelled only while nothing arrived or is billed", () => {
    const order = { quantity_received: "0.00", billed_total: "0.00" };
    assert.equal(isUntouched(order), true);
    assert.equal(isUntouched({ ...order, billed_total: "1.00" }), false);
    assert.equal(isUntouched({ ...order, quantity_received: "1.00" }), false);
  });
});

describe("the steps of an order", () => {
  const at = (order: Parameters<typeof orderProgress>[0]) => {
    const { steps, done } = orderProgress(order);
    return steps.slice(0, done).at(-1);
  };

  it("follow its status", () => {
    assert.equal(at({ status: "draft" }), "Draft");
    assert.equal(at({ status: "pending" }), "Submitted");
    assert.equal(at({ status: "approved" }), "Approved");
    assert.equal(at({ status: "sent" }), "Sent");
  });

  it("do not say an order was sent when it was not", () => {
    const { steps } = orderProgress({ status: "partial" });
    assert.equal(steps.includes("Sent"), false);
    assert.equal(at({ status: "partial" }), "Approved");
    assert.equal(
      at({ status: "partial", sent_at: "2026-12-01T08:00:00Z" }),
      "Sent"
    );
  });

  it("end when all that was ordered is billed", () => {
    const received = (billed: string) => ({
      status: "received",
      line_items: [line("2.00", "2.00", billed)],
    });
    assert.equal(at(received("1.00")), "Received");
    assert.equal(at(received("2.00")), "Billed");
  });
});

describe("recording a delivery", () => {
  const schema = receiptSchema("2026-12-02", "2026-12-17");
  const typed = (quantity: string, receivedOn = "2026-12-10") => ({
    receivedOn,
    lines: [
      { lineId: "a", left: "3.00", quantity },
      { lineId: "b", left: "5.00", quantity: "0" },
    ],
  });
  const says = (value: unknown) =>
    schema.safeParse(value).error?.issues.map(({ message }) => message);

  it("sends only what arrived", () => {
    assert.deepEqual(schema.parse(typed("2")), {
      receivedOn: "2026-12-10",
      lines: [{ lineId: "a", quantity: "2" }],
    });
  });

  it("takes no more than is left, and not nothing at all", () => {
    assert.deepEqual(says(typed("3.01")), ["Only 3 is still to arrive."]);
    assert.deepEqual(says(typed("0")), [
      "Enter how much arrived of at least one item.",
    ]);
  });

  it("is between the order and today", () => {
    assert.ok(says(typed("1", "2026-12-01")));
    assert.ok(says(typed("1", "2026-12-18")));
  });
});

describe("what a purchase sends", () => {
  it("always says whether VAT is added to the whole", () => {
    const values = documentSchema({
      missingParty: "x",
      dueTooEarly: "x",
      dueOptional: true,
    }).parse({
      ...newDocument({
        today: "2026-12-17",
        currency: "KES",
        days: 7,
        tax: "vat_16",
        terms: "",
      }),
      partyId: "v1",
      dueDate: "",
      lines: [
        {
          productId: "",
          itemName: "Paper",
          description: "",
          quantity: "2",
          unitPrice: "10.50",
          taxType: "vat_16",
        },
      ],
    });
    const body = purchaseBody(values, null);
    assert.equal(body.vatEnabled, false);
    assert.equal("currency" in body, false);
    assert.equal("productId" in (body.lineItems[0] ?? {}), false);
  });
});

describe("changing a saved purchase", () => {
  const own = { partyId: "v1", date: "", dueDate: "", reference: "" };
  const saved = { currency: "USD", vat_enabled: false };

  it("keeps its discount, which has no type", () => {
    const form = documentToForm({ ...saved, discount_percentage: "10.00" }, own);
    assert.equal(form.discountType, "percentage");
    assert.equal(form.discount, "10");
    assert.equal(documentToForm(saved, own).discount, "");
  });

  it("leaves a sale without a discount as it is", () => {
    const form = documentToForm(
      { ...saved, discount_type: null, discount_percentage: "0.00" },
      own
    );
    assert.equal(form.discount, "");
  });
});

describe("a file to attach", () => {
  const file = (name: string, size = 10) => ({ name, size });

  it("is of a type the API takes", () => {
    assert.equal(attachmentProblem(file("Invoice.PDF"), 1.5), null);
    assert.ok(attachmentProblem(file("page.html"), 1.5));
    assert.ok(attachmentProblem(file("drawing.svg"), 1.5));
    assert.ok(attachmentProblem(file("noextension"), 1.5));
    assert.ok(attachmentProblem(file("odd.constructor"), 1.5));
  });

  it("is not empty or too large", () => {
    assert.ok(attachmentProblem(file("a.pdf", 0), 1.5));
    assert.equal(attachmentProblem(file("a.pdf", 1_572_864), 1.5), null);
    assert.ok(attachmentProblem(file("a.pdf", 1_572_865), 1.5));
  });

  it("is sent as what its name says", () => {
    assert.equal(attachmentType("list.csv"), "text/csv");
    assert.equal(fileSize(2048), "2 KB");
    assert.equal(fileSize(1_572_864), "1.5 MB");
  });
});
