/** The form of a planned deal: something to take up later. */
import { z } from "zod";

import { addDays } from "../formats.ts";
import { optionalDecimal, plainDecimal } from "../numbers.ts";
import type { Schema } from "../schema.ts";
import type { Option } from "../settings/options.ts";
import { optionalText, requiredDate, requiredText } from "../texts.ts";

export const PLANNED_TYPES: readonly Option<Schema<"PlannedDealType">>[] = [
  { value: "nurture", label: "Nurture" },
  { value: "parked", label: "Parked" },
];

export const plannedSchema = z.object({
  companyId: z.string().min(1, "Choose a company."),
  title: requiredText(255, "Say what you would sell."),
  type: z.enum(["nurture", "parked"]),
  ownerId: z.string().min(1, "Choose who owns it."),
  engageOn: requiredDate(),
  estValue: optionalDecimal({ places: 2 }),
  why: optionalText({ most: 5000 }),
  nextStep: optionalText({ most: 500 }),
});

type PlannedForm = z.input<typeof plannedSchema>;

/** About a quarter away. */
const USUAL_DAYS = 90;

export const newPlanned = (
  today: string,
  from: { companyId: string; ownerId: string }
): PlannedForm => ({
  ...from,
  title: "",
  type: "nurture",
  engageOn: addDays(today, USUAL_DAYS),
  estValue: "",
  why: "",
  nextStep: "",
});

export const plannedToForm = (
  planned: Schema<"PlannedDealResponse">
): PlannedForm => ({
  companyId: planned.company.id,
  title: planned.title,
  type: planned.type,
  ownerId: planned.owner?.id ?? "",
  engageOn: planned.engage_on,
  estValue: planned.est_value ? plainDecimal(planned.est_value) : "",
  why: planned.why ?? "",
  nextStep: planned.next_step ?? "",
});
