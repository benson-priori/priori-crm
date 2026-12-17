/** How long a balance has been due, in the ages the API splits it into. */
import { addDays } from "../formats.ts";
import type { Schema } from "../schema.ts";

export type Age = Exclude<keyof Schema<"AgingBuckets">, "total">;

/** Days past the due date: the fewest and the most. */
type Days = readonly [number | null, number | null];

export const AGES: readonly { key: Age; label: string; days: Days }[] = [
  { key: "current", label: "Not yet due", days: [null, 0] },
  { key: "days_1_30", label: "1 to 30 days", days: [1, 30] },
  { key: "days_31_60", label: "31 to 60 days", days: [31, 60] },
  { key: "days_61_90", label: "61 to 90 days", days: [61, 90] },
  { key: "days_90_plus", label: "Over 90 days", days: [91, null] },
];

/** The due dates of one age on a day, to find its documents in a list. */
export function dueDatesOf(
  [fewest, most]: Days,
  asOf: string
): { dueDateFrom?: string; dueDateTo?: string } {
  return {
    ...(most !== null && { dueDateFrom: addDays(asOf, -most) }),
    ...(fewest !== null && { dueDateTo: addDays(asOf, -fewest) }),
  };
}
