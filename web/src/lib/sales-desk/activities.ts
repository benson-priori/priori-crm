/** What happens on a deal, as the API names it. */
import type { Schema } from "../schema.ts";
import type { Option } from "../settings/options.ts";
import type { Tone } from "../statuses.ts";

export type ActivityType = Schema<"DealActivityType">;

export const ACTIVITIES: Record<ActivityType, { label: string; tone: Tone }> = {
  call: { label: "Call", tone: "info" },
  email: { label: "Email", tone: "accent" },
  meeting: { label: "Meeting", tone: "ok" },
  note: { label: "Note", tone: "neutral" },
  stage: { label: "Stage", tone: "warn" },
  quote: { label: "Quote", tone: "accent" },
  won: { label: "Won", tone: "ok" },
  lost: { label: "Lost", tone: "bad" },
};

const options = <T extends ActivityType>(types: readonly T[]): Option<T>[] =>
  types.map((value) => ({ value, label: ACTIVITIES[value].label }));

/** What a follow-up can be. */
export const FOLLOW_UP_TYPES = options(["call", "email", "meeting"]);
/** What someone can log. */
export const LOGGED_TYPES = options(["call", "email", "meeting", "note"]);
