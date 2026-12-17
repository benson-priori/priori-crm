import { ChartNoAxesColumn, Table } from "lucide-react";
import { useState } from "react";

import { IconButton } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { AmountText, DateText, Money } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { cn } from "@/lib/cn";
import { shortNumber } from "@/lib/formats";
import { axisTicks, bucketLabels } from "@/lib/reports/figures";

/** Checked to be told apart with every kind of colour vision. */
const COLOURS = {
  in: "bg-profit",
  out: "bg-expenses",
  other: "bg-cash",
} as const;

export interface Series {
  label: string;
  colour: keyof typeof COLOURS;
}

/** The two amounts of one week or month. */
export interface Bucket {
  from: string;
  to: string;
  amounts: readonly [string, string];
}

const HEIGHT = "h-44";

/**
 * Two amounts side by side over time, in one currency. Each group of bars
 * shows its amounts when it is pointed at or tabbed to, and the same figures
 * can be read in a table.
 */
export function BarChart({
  title,
  series,
  buckets,
  granularity,
  currency,
  className = "mb-4",
}: {
  title: string;
  series: readonly [Series, Series];
  buckets: readonly Bucket[];
  granularity: "week" | "month";
  currency: string;
  className?: string;
}) {
  const [table, setTable] = useState(false);
  const ticks = axisTicks(
    Math.max(...buckets.flatMap(({ amounts }) => amounts.map(Number)), 0)
  );
  const top = ticks[0] ?? 1;
  const labels = bucketLabels(
    buckets.map(({ from }) => from),
    granularity
  );
  const every = Math.ceil(buckets.length / 12);
  const everyOnPhone = Math.ceil(buckets.length / 6);

  return (
    <Card
      className={className}
      title={title}
      description={`${granularity === "week" ? "By week" : "By month"}, in ${currency}`}
      actions={
        <IconButton
          icon={table ? ChartNoAxesColumn : Table}
          label={table ? "Show as a chart" : "Show as a table"}
          onClick={() => setTable(!table)}
        />
      }
    >
      {table ? (
        <DataTable
          label={title}
          rows={buckets}
          rowKey={({ from }) => from}
          columns={[
            {
              key: "from",
              header: "Period",
              cell: (bucket) => <Days bucket={bucket} />,
            },
            ...series.map(({ label }, at) => ({
              key: label,
              header: label,
              align: "end" as const,
              cell: ({ amounts }: Bucket) => (
                <AmountText amount={amounts[at] ?? 0} />
              ),
            })),
          ]}
        />
      ) : (
        <figure aria-label={`${title}, ${series.map(({ label }) => label).join(" and ")}`}>
          <figcaption className="mb-3 flex flex-wrap gap-4 text-xs text-muted">
            {series.map((of) => (
              <Key key={of.label} of={of} />
            ))}
          </figcaption>
          <div className="flex gap-2">
            <div
              aria-hidden
              className={cn(
                "figures relative w-9 shrink-0 text-end text-2xs text-muted",
                HEIGHT
              )}
            >
              {ticks.map((tick) => (
                <span
                  key={tick}
                  className="absolute end-0 -translate-y-1/2"
                  style={{ top: `${(1 - tick / top) * 100}%` }}
                >
                  {shortNumber(tick)}
                </span>
              ))}
            </div>
            <div className="relative min-w-0 grow">
              <div aria-hidden className={cn("absolute inset-x-0 top-0", HEIGHT)}>
                {ticks.map((tick) => (
                  <div
                    key={tick}
                    className={cn(
                      "absolute inset-x-0 h-px",
                      tick ? "bg-line" : "bg-line-3"
                    )}
                    style={{ top: `${(1 - tick / top) * 100}%` }}
                  />
                ))}
              </div>
              <ul className="relative flex">
                {buckets.map((bucket, index) => (
                  <li
                    key={bucket.from}
                    tabIndex={0}
                    className="group min-w-0 flex-1 md:relative rounded-md focus-visible:-outline-offset-2"
                  >
                    <div
                      aria-hidden
                      className={cn(
                        "flex items-end justify-center gap-0.5 rounded-md px-1 group-hover:bg-neutral-bg/60",
                        HEIGHT
                      )}
                    >
                      {series.map(({ label, colour }, at) => (
                        <div
                          key={label}
                          className={cn(
                            "w-full max-w-5.5 rounded-t-sm",
                            COLOURS[colour]
                          )}
                          style={{
                            height: `${(Math.max(0, Number(bucket.amounts[at])) / top) * 100}%`,
                          }}
                        />
                      ))}
                    </div>
                    <div
                      aria-hidden
                      className="relative h-5 text-2xs text-muted"
                    >
                      <span
                        className={cn(
                          "absolute start-1/2 top-1 -translate-x-1/2 whitespace-nowrap",
                          index % every > 0 && "md:hidden",
                          index % everyOnPhone > 0 && "max-md:hidden"
                        )}
                      >
                        {labels[index]}
                      </span>
                    </div>
                    <div
                      className={cn(
                        "pointer-events-none absolute top-2 z-10 flex flex-col gap-1 rounded-panel border border-line bg-surface px-3 py-2 text-xs opacity-0 shadow-float group-hover:opacity-100 group-focus-visible:opacity-100",
                        "max-md:start-1/2 max-md:-translate-x-1/2",
                        index < buckets.length / 2
                          ? "md:start-1/2"
                          : "md:end-1/2"
                      )}
                    >
                      <span className="font-medium whitespace-nowrap text-head">
                        <Days bucket={bucket} />
                      </span>
                      {series.map((of, at) => (
                        <span
                          key={of.label}
                          className="flex items-center justify-between gap-4"
                        >
                          <Key of={of} />
                          <span className="text-head">
                            <Money
                              amount={bucket.amounts[at] ?? 0}
                              currency={currency}
                            />
                          </span>
                        </span>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </figure>
      )}
    </Card>
  );
}

const Key = ({ of: { label, colour } }: { of: Series }) => (
  <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
    <span aria-hidden className={cn("size-2 rounded-xs", COLOURS[colour])} />
    {label}
  </span>
);

const Days = ({ bucket: { from, to } }: { bucket: Bucket }) => (
  <span>
    <DateText value={from} />
    {from !== to && (
      <>
        {" "}
        to <DateText value={to} />
      </>
    )}
  </span>
);
