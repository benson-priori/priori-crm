/** What recording a delivery accepts. */
import { z } from "zod";

import {
  decimal,
  isNegative,
  isZero,
  plainDecimal,
  subtractAmounts,
} from "../numbers.ts";

/** `from` is the date of the order and `today` the organisation's. */
export const receiptSchema = (from: string, today: string) =>
  z
    .object({
      receivedOn: z
        .string()
        .min(1, "Enter the date.")
        .refine((date) => date <= today, "The date cannot be in the future.")
        .refine((date) => date >= from, {
          message: "The date cannot be before the order's own date.",
        }),
      lines: z.array(
        z
          .object({
            lineId: z.string(),
            /** Still to arrive. */
            left: z.string(),
            quantity: decimal({ places: 2, digits: 8 }),
          })
          .superRefine(({ left, quantity }, context) => {
            if (!quantity || !isNegative(subtractAmounts(left, quantity))) return;
            context.addIssue({
              code: "custom",
              path: ["quantity"],
              message: `Only ${plainDecimal(left)} is still to arrive.`,
            });
          })
      ),
    })
    .refine(
      ({ lines }) => lines.some(({ quantity }) => !isZero(quantity)),
      { path: ["lines"], message: "Enter how much arrived of at least one item." }
    )
    .transform(({ receivedOn, lines }) => ({
      receivedOn,
      lines: lines
        .filter(({ quantity }) => !isZero(quantity))
        .map(({ lineId, quantity }) => ({ lineId, quantity })),
    }));
