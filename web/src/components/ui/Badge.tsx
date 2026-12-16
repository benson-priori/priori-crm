import type { ReactNode } from "react";

import { cn } from "@/lib/cn";
import {
  STATUSES,
  type StatusKind,
  type StatusLook,
  type StatusOf,
  type Tone,
} from "@/lib/statuses";

const TONES: Record<Tone, string> = {
  neutral: "bg-neutral-bg text-neutral",
  info: "bg-info-bg text-info",
  accent: "bg-accent-50 text-accent",
  ok: "bg-ok-bg text-ok",
  warn: "bg-warn-bg text-warn",
  bad: "bg-bad-bg text-bad",
};

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: Tone;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.25 py-0.5 text-xs font-medium whitespace-nowrap",
        TONES[tone]
      )}
    >
      {children}
    </span>
  );
}

/** A record's status: `<StatusBadge kind="invoice" status={invoice.status} />`. */
export function StatusBadge<K extends StatusKind>({
  kind,
  status,
}: {
  kind: K;
  status: StatusOf<K>;
}) {
  const looks: Partial<Record<string, StatusLook>> = STATUSES[kind];
  // A status newer than this build still shows, as the API wrote it.
  const { label, tone } = looks[status] ?? { label: status, tone: "neutral" };
  return <Badge tone={tone}>{label}</Badge>;
}
