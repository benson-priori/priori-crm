/**
 * Open deals by stage, in one currency. Nothing is converted, so the strip
 * says when there are open deals in a currency it leaves out.
 */

import { formatDeskMoneyCompact, type PipelineSummary } from "@/services/salesDeskApi";

function Column({
    label,
    headline,
    caption,
}: Readonly<{ label: string; headline: string; caption: string }>) {
    return (
        <div className="border-sd-border px-4 py-3 last:border-r-0 lg:border-r">
            <p className="text-dense-xs font-bold tracking-[0.25px] text-sd-muted uppercase">
                {label}
            </p>
            <p className="pt-1 text-dense-md font-bold text-sd-ink">{headline}</p>
            <p className="pt-0.5 text-dense-sm text-sd-muted">{caption}</p>
        </div>
    );
}

export function StageSummaryStrip({ summary }: Readonly<{ summary: PipelineSummary }>) {
    const { stages, currency } = summary;
    const leftOut = summary.currencies.filter((code) => code !== currency);
    const inCurrency = stages.reduce((count, stage) => count + stage.deal_count, 0);

    return (
        <div className="flex flex-col gap-1.5">
            <div className="grid grid-cols-1 divide-y divide-sd-border rounded-2xl border border-sd-border bg-sd-card sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-5">
                {stages.map((stage) => (
                    <Column
                        key={stage.key}
                        label={stage.label}
                        headline={formatDeskMoneyCompact(stage.value, currency)}
                        caption={`${stage.deal_count} open`}
                    />
                ))}
                <Column
                    label={`Open pipeline (${currency})`}
                    headline={formatDeskMoneyCompact(summary.open_value, currency)}
                    caption={`${inCurrency} open · ${formatDeskMoneyCompact(
                        summary.weighted_value,
                        currency
                    )} weighted`}
                />
            </div>
            {leftOut.length > 0 && (
                <p className="text-dense-sm text-sd-muted">
                    Not included: open deals in {leftOut.join(", ")}.
                </p>
            )}
        </div>
    );
}
