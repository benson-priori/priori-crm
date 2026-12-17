/** How much of an order arrived, was billed, and is left. Quantities are text. */
import { isNegative, isZero, plainDecimal, subtractAmounts } from "../numbers.ts";

interface Line {
  quantity: string;
  quantity_received: string;
  quantity_billed: string;
}

const above = (quantity: string) => !isZero(quantity) && !isNegative(quantity);

/** Still to arrive. */
export const toReceive = (
  line: Pick<Line, "quantity" | "quantity_received">
): string => subtractAmounts(line.quantity, line.quantity_received);

export const linesToReceive = <T extends Line>(lines: readonly T[]): T[] =>
  lines.filter((line) => above(toReceive(line)));

/**
 * What billing the order now would bill. Once anything has arrived only what
 * arrived is billed; before that, the whole order. The API has the same rule.
 */
export function linesToBill<T extends Line>(
  lines: readonly T[]
): { line: T; quantity: string }[] {
  const arrived = lines.some((line) => above(line.quantity_received));
  return lines
    .map((line) => ({
      line,
      quantity: subtractAmounts(
        arrived ? line.quantity_received : line.quantity,
        line.quantity_billed
      ),
    }))
    .filter(({ quantity }) => above(quantity));
}

/** Nothing arrived and nothing is billed, so it can still be cancelled. */
export const isUntouched = (order: {
  quantity_received: string;
  billed_total: string;
}): boolean => isZero(order.quantity_received) && isZero(order.billed_total);

/** "7 of 30". */
export const receivedText = (order: {
  quantity_received: string;
  quantity_ordered: string;
}): string =>
  `${plainDecimal(order.quantity_received)} of ${plainDecimal(order.quantity_ordered)}`;

/**
 * The way an order goes, and how many of its steps are behind it. Goods can
 * arrive for an order nobody sent from here, and then it is not said to be.
 */
export function orderProgress({
  status,
  sent_at: sentAt,
  line_items: lines = [],
}: {
  status: string;
  sent_at?: string | null;
  line_items?: readonly Line[];
}): { steps: string[]; done: number } {
  const arrived = status === "partial" || status === "received";
  const start = ["Draft", "Submitted", "Approved"];
  if (!arrived || sentAt) start.push("Sent");
  const steps = [...start, "Received", "Billed"];
  if (status === "received") {
    const billed = lines.every((line) =>
      isZero(subtractAmounts(line.quantity, line.quantity_billed))
    );
    return { steps, done: steps.length - (billed ? 0 : 1) };
  }
  if (status === "partial") return { steps, done: start.length };
  const at = ["draft", "pending", "approved", "sent"].indexOf(status);
  return { steps, done: Math.max(at, 0) + 1 };
}
