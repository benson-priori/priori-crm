/** Text fields of a form. What is left empty is sent as null. */
import { z } from "zod";

import { orNull } from "./settings/changes.ts";

export const optionalText = ({ least = 1, most }: { least?: number; most: number }) =>
  z
    .string()
    .trim()
    .refine((value) => !value || value.length >= least, {
      message: `Use at least ${least} characters.`,
    })
    .refine((value) => value.length <= most, {
      message: `Use at most ${most} characters.`,
    })
    .transform(orNull);

export const requiredText = (most: number, missing: string) =>
  z.string().trim().min(1, missing).max(most, `Use at most ${most} characters.`);

/** A date, which its field leaves empty until it is whole. */
export const requiredDate = (missing = "Enter the date.") =>
  z.string().min(1, missing);

export const optionalEmail = z
  .string()
  .trim()
  .refine((value) => !value || z.email().safeParse(value).success, {
    message: "Enter an email address such as name@example.com.",
  })
  .transform(orNull);
