import { ArrowDown, ArrowUp } from "lucide-react";

import { cn } from "@/lib/cn";
import type { Amount } from "@/lib/formats";
import { changeText } from "@/lib/reports/figures";

/** A figure beside the same figure of the comparison period. */
export interface Changed {
  amount: Amount;
  previous: Amount | null | undefined;
  /** The API's. */
  percent: number | null | undefined;
}

/**
 * How much a figure went up or down: green when that is good, red when it is
 * bad. Nothing without a comparison.
 */
export function Change({
  amount,
  previous,
  percent,
  good = "up",
}: Changed & { good?: "up" | "down" | "neither" }) {
  const change = changeText(amount, previous, percent);
  if (!change) return null;
  const { text, direction } = change;
  const Arrow = direction === "up" ? ArrowUp : ArrowDown;
  return (
    <span
      className={cn(
        "figures inline-flex items-center gap-0.5 font-medium whitespace-nowrap",
        direction === "none" || good === "neither"
          ? "text-muted"
          : direction === good
            ? "text-ok"
            : "text-bad"
      )}
    >
      {direction !== "none" && (
        <>
          <Arrow size={11} aria-hidden />
          <span className="sr-only">{direction === "up" ? "Up" : "Down"}</span>
        </>
      )}
      {text}
    </span>
  );
}
