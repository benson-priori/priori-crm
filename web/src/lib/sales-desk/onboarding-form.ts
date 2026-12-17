/** The forms of an onboarding: starting one, its dates, and one task. */
import { z } from "zod";

import { addDays } from "../formats.ts";
import type { Schema } from "../schema.ts";
import { optionalText, requiredDate, requiredText } from "../texts.ts";

/** Go-live is usually about this long after the start. */
const USUAL_DAYS = 30;

const inOrder = (
  { startOn, targetOn }: { startOn: string; targetOn: string },
  context: z.RefinementCtx
) => {
  if (startOn && targetOn && targetOn < startOn) {
    context.addIssue({
      code: "custom",
      path: ["targetOn"],
      message: "This cannot be before the start.",
    });
  }
};

const shared = {
  ownerId: z.string().min(1, "Choose who delivers it."),
  startOn: requiredDate(),
  targetOn: requiredDate(),
};

export const startSchema = z
  .object({ companyId: z.string().min(1, "Choose a company."), ...shared })
  .superRefine(inOrder);

export const newOnboarding = (
  today: string,
  from: { companyId: string; ownerId: string }
): z.input<typeof startSchema> => ({
  ...from,
  startOn: today,
  targetOn: addDays(today, USUAL_DAYS),
});

export const onboardingSchema = z
  .object({ ...shared, notes: optionalText({ most: 10_000 }) })
  .superRefine(inOrder);

export const onboardingToForm = (
  onboarding: Schema<"OnboardingResponse">
): z.input<typeof onboardingSchema> => ({
  ownerId: onboarding.owner.id,
  startOn: onboarding.start_on,
  targetOn: onboarding.target_on ?? "",
  notes: onboarding.notes ?? "",
});

export const taskSchema = z.object({
  label: requiredText(255, "Say what has to be done."),
  note: optionalText({ most: 2000 }),
});
