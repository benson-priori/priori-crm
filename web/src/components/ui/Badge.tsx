import type { ReactNode } from "react";

import { TONES } from "@/components/ui/tones";
import { cn } from "@/lib/cn";
import {
  statusLook,
  type StatusKind,
  type StatusOf,
  type Tone,
} from "@/lib/statuses";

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
  const { label, tone } = statusLook(kind, status);
  return <Badge tone={tone}>{label}</Badge>;
}
