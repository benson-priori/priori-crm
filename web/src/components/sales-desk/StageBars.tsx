import { Link } from "react-router-dom";

import { Money } from "@/components/ui/Figures";
import type { Schema } from "@/lib/schema";
import { STAGE_OPTIONS } from "@/lib/sales-desk/deals";

/** How much is at each stage, against the stage with the most. */
export function StageBars({
  stages,
  currency,
  to,
}: {
  stages: readonly Schema<"DealStageTotal">[];
  currency: string;
  /** The deals of a stage, when they can be opened. */
  to: (stage: string) => string | undefined;
}) {
  const most = Math.max(1, ...stages.map(({ value }) => Number(value)));
  return (
    <ul className="flex flex-col gap-3.5 text-sm">
      {stages.map(({ stage, deal_count, value }) => {
        const label = STAGE_OPTIONS.find((item) => item.value === stage)?.label;
        const address = to(stage);
        return (
          <li key={stage}>
            <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-x-3">
              <span>
                {address ? (
                  <Link to={address} className="hover:text-accent">
                    {label}
                  </Link>
                ) : (
                  label
                )}
                <span className="figures ms-2 text-xs text-muted">
                  {deal_count}
                </span>
              </span>
              <span className="text-head">
                <Money amount={value} currency={currency} />
              </span>
            </div>
            <div
              aria-hidden
              className="h-2 overflow-hidden rounded-full bg-neutral-bg"
            >
              <div
                className="h-full rounded-full bg-accent"
                style={{ width: `${(Number(value) / most) * 100}%` }}
              />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
