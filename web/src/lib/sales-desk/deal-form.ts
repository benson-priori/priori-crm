/** The forms of a deal: the deal itself, what happened, and what comes next. */
import { z } from "zod";

import { addDays } from "../formats.ts";
import { decimal, optionalWhole, plainDecimal } from "../numbers.ts";
import type { Schema } from "../schema.ts";
import { changedFields } from "../settings/changes.ts";
import { optionalText, requiredDate, requiredText } from "../texts.ts";
import { LOST_REASONS } from "./deals.ts";

type Deal = Schema<"DealResponse">;

const followUpType = z.enum(["call", "email", "meeting"]);
const followUpNote = optionalText({ most: 500 });

export const followUpSchema = z.object({
  date: requiredDate(),
  type: followUpType,
  note: followUpNote,
});

/** Left out of a bigger form when it has no date. */
const optionalFollowUp = z
  .object({ date: z.string(), type: followUpType, note: followUpNote })
  .transform((value): z.output<typeof followUpSchema> | null =>
    value.date ? value : null
  );

const NO_FOLLOW_UP = { date: "", type: "call", note: "" } as const;

export const dealSchema = z.object({
  companyId: z.string().min(1, "Choose a company."),
  name: requiredText(255, "Say what you are selling."),
  value: z
    .string()
    .transform((text) => text.trim() || "0")
    .pipe(decimal({ places: 2 })),
  currency: z.string().min(1, "Choose a currency."),
  expectedClose: requiredDate(),
  stage: z.enum([
    "activation",
    "qualification",
    "proposal_quote",
    "negotiation",
  ]),
  probability: optionalWhole({ min: 0, max: 100 }),
  ownerId: z.string().min(1, "Choose who owns it."),
  description: optionalText({ most: 5000 }),
  followUp: optionalFollowUp,
});

export type DealForm = z.input<typeof dealSchema>;
export type DealValues = z.output<typeof dealSchema>;

/** Most deals take about this long. */
const USUAL_DAYS = 30;

export const newDeal = (
  today: string,
  from: { companyId?: string; currency: string; ownerId: string }
): DealForm => ({
  companyId: from.companyId ?? "",
  name: "",
  value: "",
  currency: from.currency,
  expectedClose: addDays(today, USUAL_DAYS),
  stage: "activation",
  probability: "",
  ownerId: from.ownerId,
  description: "",
  followUp: NO_FOLLOW_UP,
});

export const dealToForm = (deal: Deal): DealForm => ({
  companyId: deal.company.id,
  name: deal.name,
  value: plainDecimal(deal.value),
  currency: deal.currency,
  expectedClose: deal.expected_close ?? "",
  stage: deal.stage,
  probability: deal.probability_override?.toString() ?? "",
  ownerId: deal.owner.id,
  description: deal.description ?? "",
  followUp: NO_FOLLOW_UP,
});

/** What differs. The follow-up is changed on its own. */
export function dealChanges(
  opened: DealForm,
  values: DealValues
): Schema<"DealUpdate"> {
  const before = dealSchema.safeParse(opened).data;
  const changes: Schema<"DealUpdate"> & Partial<DealValues> =
    changedFields<DealValues>(before ?? {}, values);
  delete changes.followUp;
  return changes;
}

export const activitySchema = z
  .object({
    type: z.enum(["call", "email", "meeting", "note"]),
    activityDate: requiredDate(),
    note: requiredText(5000, "Say what happened."),
    next: z.enum(["keep", "plan", "none"]),
    followUp: z.object({
      date: z.string(),
      type: followUpType,
      note: followUpNote,
    }),
  })
  .superRefine(({ next, followUp }, context) => {
    if (next === "plan" && !followUp.date) {
      context.addIssue({
        code: "custom",
        path: ["followUp", "date"],
        message: "Enter the date.",
      });
    }
  });

export type ActivityForm = z.input<typeof activitySchema>;

/** What to log, and for a follow-up that is done: what was planned. */
export const newActivity = (
  today: string,
  done: Deal["follow_up"] = null
): ActivityForm => ({
  type: done?.type ?? "call",
  activityDate: today,
  note: done?.note ?? "",
  next: done ? "none" : "keep",
  followUp: NO_FOLLOW_UP,
});

/** The API keeps the planned follow-up when it is left out; null removes it. */
export const toActivity = ({
  next,
  followUp,
  ...activity
}: z.output<typeof activitySchema>): Schema<"DealActivityCreate"> => ({
  ...activity,
  ...(next !== "keep" && { followUp: next === "plan" ? followUp : null }),
});

export const lostSchema = z.object({
  reason: z.enum(LOST_REASONS, "Choose why it was lost."),
  note: optionalText({ most: 5000 }),
});

export const parkSchema = z.object({
  parkedUntil: requiredDate(),
  note: requiredText(5000, "Say why it waits."),
});
