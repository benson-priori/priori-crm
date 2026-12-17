import type { Tone } from "@/lib/statuses";

/** The background and text colour of each tone, in badges and small icons. */
export const TONES: Record<Tone, string> = {
  neutral: "bg-neutral-bg text-neutral",
  info: "bg-info-bg text-info",
  accent: "bg-accent-50 text-accent",
  ok: "bg-ok-bg text-ok",
  warn: "bg-warn-bg text-warn",
  bad: "bg-bad-bg text-bad",
};
