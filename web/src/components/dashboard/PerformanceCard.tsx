import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";

import { Money } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { cn } from "@/lib/cn";
import type { Performance } from "@/services/dashboard";

const TONES = {
  ok: "bg-ok",
  warn: "bg-warn",
  bad: "bg-bad",
  info: "bg-cash",
  accent: "bg-accent",
} as const;

interface Bar {
  label: string;
  of: Performance;
  /** What the amount is a part of: "of Ksh 100 invoiced". */
  against: string;
  /** Said when there is nothing to measure against. */
  nothing: string;
  tone: (percent: number) => keyof typeof TONES;
}

/** One side of the business in two bars. The whole card opens its details. */
export function PerformanceCard({
  title,
  period,
  currency,
  to,
  opens,
  bars,
}: {
  title: string;
  period: string;
  currency: string;
  to: string;
  /** The name of what it opens. */
  opens: string;
  bars: readonly (Bar | null)[];
}) {
  return (
    <div className="relative rounded-card focus-within:shadow-float hover:shadow-float">
      <Card
        title={title}
        description={period}
        actions={
          <Link
            to={to}
            className="inline-flex items-center gap-1 text-sm font-medium text-accent after:absolute after:inset-0"
          >
            {opens}
            <ArrowRight size={13} aria-hidden />
          </Link>
        }
      >
        <div className="grid gap-5 sm:grid-cols-2">
          {bars.map(
            (bar) =>
              bar && (
                <PerformanceBar key={bar.label} bar={bar} currency={currency} />
              )
          )}
        </div>
      </Card>
    </div>
  );
}

function PerformanceBar({
  bar: { label, of, against, nothing, tone },
  currency,
}: {
  bar: Bar;
  currency: string;
}) {
  const { percent, amount, target } = of;
  const known = percent !== null && percent !== undefined;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <span>{label}</span>
        <span className="figures font-semibold text-head">
          {known ? `${percent}%` : "—"}
        </span>
      </div>
      <div
        aria-hidden
        className="my-2 h-2 overflow-hidden rounded-full bg-neutral-bg"
      >
        {known && percent > 0 && (
          <div
            className={cn("h-full rounded-full", TONES[tone(percent)])}
            style={{ width: `${Math.min(100, Math.max(2, percent))}%` }}
          />
        )}
      </div>
      <p className="text-xs text-muted">
        {known ? (
          <>
            <Money amount={amount} currency={currency} /> of{" "}
            <Money amount={target ?? "0"} currency={currency} /> {against}
          </>
        ) : (
          nothing
        )}
      </p>
    </div>
  );
}
