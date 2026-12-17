/** How a deal is written and narrowed. */
import type { Schema } from "../schema.ts";
import type { Option } from "../settings/options.ts";
import { DEAL_STAGES } from "../settings/values.ts";
import type { StatusLook, Tone } from "../statuses.ts";

export type Stage = Schema<"DealStage">;

const STAGE_TONES: Record<Stage, Tone> = {
  activation: "neutral",
  qualification: "info",
  proposal_quote: "accent",
  negotiation: "warn",
};

export const STAGE_OPTIONS: readonly Option<Stage>[] = DEAL_STAGES.map(
  ({ key, label }) => ({ value: key, label })
);

const CLOSED: Record<
  Exclude<Schema<"DealStatus">, "open">,
  StatusLook
> = {
  won: { label: "Won", tone: "ok" },
  lost: { label: "Lost", tone: "bad" },
  parked: { label: "Parked", tone: "neutral" },
};

/** An open deal is at a stage. One that is not says how it ended up. */
export function dealLook({
  status,
  stage,
}: {
  status: Schema<"DealStatus">;
  stage: Stage;
}): StatusLook {
  if (status !== "open") return CLOSED[status];
  return {
    label: STAGE_OPTIONS.find(({ value }) => value === stage)?.label ?? stage,
    tone: STAGE_TONES[stage],
  };
}

export const LOST_REASONS = [
  "Price too high",
  "Lost to competitor",
  "Bad timing",
  "No budget",
  "Went direct to Microsoft",
  "No decision / went silent",
] as const satisfies readonly Schema<"DealLostReason">[];

export const CLOSE_WINDOWS: readonly Option<Schema<"DealCloseWindow">>[] = [
  { value: "overdue", label: "Past the expected close" },
  { value: "next_30_days", label: "Closing in 30 days" },
  { value: "this_month", label: "Closing this month" },
  { value: "this_quarter", label: "Closing this quarter" },
  { value: "next_quarter", label: "Closing next quarter" },
];

export const FOCUSES: readonly Option<Schema<"DealFocus">>[] = [
  { value: "attention", label: "Needs attention" },
  { value: "high_value", label: "High value" },
  { value: "follow_up_overdue", label: "Follow-up overdue" },
  { value: "closing_soon", label: "Closing soon" },
  { value: "stalled", label: "No activity lately" },
];
