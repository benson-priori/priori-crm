/**
 * Sales Desk dashboard.
 *
 * Where the pipeline stands, how it closed over the last year, why the lost
 * deals were lost, and how each rep is tracking against quota.
 *
 * The figures are in one currency; deals in another are left out, and the page
 * says how many. The rep filter and the currency are page-level state
 * shared by every widget — the same selector pattern as the Business Central
 * dashboard — so the widgets still load together in one effect, now behind a
 * stale-response guard.
 */

import { useEffect, useRef, useState } from "react";

import { Avatar } from "@/components/ui/Avatar";
import { InlineSelect } from "@/components/ui/InlineSelect";
import { KpiCard } from "@/components/ui/KpiCard";
import { LoadingState } from "@/components/ui/LoadingState";
import { ProgressBar } from "@/components/ui/ProgressBar";
import { useSalesReps } from "@/hooks/useSalesReps";
import { plural } from "@/lib/utils";
import {
    BILLING_CURRENCIES,
    DEFAULT_DESK_CURRENCY,
    formatDeskMoney,
    getSalesDeskDashboard,
    type BillingCurrency,
    type BookingsPoint,
    type CloseReasonSlice,
    type RepQuotaLine,
    type SalesDeskSummary,
    type StagePipelineLine,
} from "@/services/salesDeskApi";
import { BookingsTrendChart } from "./components/BookingsTrendChart";
import { DeskPanel } from "./components/DeskPanel";

/** "1 KES deal, 2 EUR deals". */
const otherDeals = (counts: Record<string, number>) =>
    Object.entries(counts)
        .map(([currency, count]) => plural(count, `${currency} deal`))
        .join(", ");

/** The desk's currency lens offers the billable currencies (KES/USD). */
const DESK_CURRENCY_OPTIONS = BILLING_CURRENCIES.map((currency) => ({
    value: currency,
    label: currency,
}));

interface DashboardData {
    summary: SalesDeskSummary;
    stages: StagePipelineLine[];
    bookings: BookingsPoint[];
    closeReasons: CloseReasonSlice[];
    reps: RepQuotaLine[];
}

// Section: open pipeline broken down by stage

function PipelineByStagePanel({
    stages,
    currency,
}: Readonly<{ stages: StagePipelineLine[]; currency: BillingCurrency }>) {
    return (
        <DeskPanel title="Active pipeline by stage">
            <div className="flex flex-col gap-3">
                {stages.map((line) => (
                    <div key={line.stage}>
                        <div className="flex items-start justify-between gap-4">
                            <span className="text-xs font-medium text-sd-ink">{line.stage}</span>
                            <span className="text-xs text-sd-muted">
                                {formatDeskMoney(line.amount, currency)} &middot;{" "}
                                {plural(line.deal_count, "deal")}
                            </span>
                        </div>
                        <div className="pt-1">
                            <ProgressBar
                                percent={line.share * 100}
                                height={8}
                                aria-label={`${line.stage} share of open pipeline`}
                            />
                        </div>
                    </div>
                ))}
            </div>
        </DeskPanel>
    );
}

// Section: why this quarter's lost deals were lost

function CloseReasonsPanel({ reasons }: Readonly<{ reasons: CloseReasonSlice[] }>) {
    return (
        <DeskPanel title="Lost deals by reason">
            <p className="-mt-3 pb-3 text-xs text-sd-muted">This quarter</p>
            <div className="flex flex-col gap-3">
                {reasons.map((line) => (
                    <div key={line.reason}>
                        <div className="flex items-start justify-between gap-4">
                            <span className="text-xs font-medium text-sd-ink">{line.reason}</span>
                            <span className="text-xs text-sd-muted">
                                {plural(line.count, "deal")}
                            </span>
                        </div>
                        <div className="pt-1">
                            <ProgressBar
                                percent={line.share * 100}
                                height={8}
                                aria-label={`${line.reason} share of lost deals`}
                            />
                        </div>
                    </div>
                ))}
            </div>
        </DeskPanel>
    );
}

// Section: what each rep won this quarter against quota

function RepQuotaPanel({
    reps,
    currency,
}: Readonly<{ reps: RepQuotaLine[]; currency: BillingCurrency }>) {
    return (
        <DeskPanel title="Won vs. quota this quarter">
            <div className="flex flex-col gap-4">
                {reps.map((rep) => (
                    <div key={rep.id} className="flex items-center gap-4">
                        <Avatar
                            name={rep.name}
                            initials={rep.initials}
                            color={rep.color}
                            size={32}
                        />

                        <div className="min-w-0 flex-1">
                            <div className="flex items-start justify-between gap-4">
                                <span className="truncate text-xs font-medium text-sd-ink">
                                    {rep.name}
                                </span>
                                <span className="shrink-0 text-xs text-sd-muted">
                                    {formatDeskMoney(rep.won_value, currency)} /{" "}
                                    {rep.quota === null
                                        ? "no quota"
                                        : formatDeskMoney(rep.quota, currency)}
                                </span>
                            </div>
                            <div className="pt-1">
                                <ProgressBar
                                    percent={rep.attainment ?? 0}
                                    height={8}
                                    color={rep.color}
                                    aria-label={`${rep.name} won against quota`}
                                />
                            </div>
                        </div>

                        <span className="w-10 shrink-0 text-right text-xs font-semibold text-sd-muted">
                            {rep.attainment === null ? "—" : `${rep.attainment}%`}
                        </span>
                    </div>
                ))}
            </div>
        </DeskPanel>
    );
}

// Page root

export default function SalesDeskDashboardPage() {
    const [data, setData] = useState<DashboardData | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    // Page-level lenses: which rep's book, in which reporting currency.
    const [ownerId, setOwnerId] = useState("");
    const [currency, setCurrency] = useState<BillingCurrency>(DEFAULT_DESK_CURRENCY);
    const { reps: salesReps } = useSalesReps();

    // Stale-response guard: only the latest request may write state. The
    // loading flag is raised in the lens handlers (never synchronously in
    // this effect, per the hooks lint rule); mount starts with it already up.
    const seqRef = useRef(0);
    useEffect(() => {
        const seq = ++seqRef.current;

        getSalesDeskDashboard(ownerId || undefined, currency)
            .then((dashboard) => {
                if (seq !== seqRef.current) return;
                setData({
                    summary: dashboard.summary,
                    stages: dashboard.by_stage,
                    bookings: dashboard.bookings,
                    closeReasons: dashboard.close_reasons,
                    reps: dashboard.rep_quota,
                });
                setError(null);
            })
            .catch((err) => {
                if (seq !== seqRef.current) return;
                setError(err instanceof Error ? err.message : "Failed to load the sales desk");
            })
            .finally(() => {
                if (seq === seqRef.current) setIsLoading(false);
            });
    }, [ownerId, currency]);

    const repOptions = [
        { value: "", label: "All reps" },
        ...salesReps.map((rep) => ({ value: rep.id, label: rep.name })),
    ];

    return (
        <div className="flex flex-col gap-6">
            <div className="flex flex-col gap-4 xl:flex-row xl:items-center mb-4">
                <div className="flex flex-col gap-4 sm:w-full sm:flex-row sm:items-center sm:justify-end-safe">
                    <InlineSelect
                        options={repOptions}
                        value={ownerId}
                        onChange={(value) => {
                            setOwnerId(value);
                            setIsLoading(true);
                        }}
                        aria-label="Filter by sales rep"
                        triggerClassName="bg-white px-4 py-3 rounded-2xl"
                    />
                    <InlineSelect
                        options={DESK_CURRENCY_OPTIONS}
                        value={currency}
                        onChange={(value) => {
                            setCurrency(value as BillingCurrency);
                            setIsLoading(true);
                        }}
                        aria-label="Currency"
                        triggerClassName="bg-white px-4 py-3 rounded-2xl"
                    />

                </div>
            </div>

            {error && (
                <div className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                    {error}
                </div>
            )}

            {isLoading && !data && (
                <LoadingState message="Loading the sales desk..." className="h-64" />
            )}

            {data && (
                <>
                    {Object.keys(data.summary.other_currencies).length > 0 && (
                        <p className="text-xs text-sd-muted">
                            Only {data.summary.currency} deals are counted. Also open:{" "}
                            {otherDeals(data.summary.other_currencies)}.
                        </p>
                    )}
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                        <KpiCard
                            label="Pipeline (weighted)"
                            value={formatDeskMoney(
                                data.summary.weighted_pipeline,
                                data.summary.currency
                            )}
                            subline={plural(data.summary.open_deal_count, "open deal")}
                            tone="info"
                        />
                        <KpiCard
                            label="Total ARR pipeline"
                            value={formatDeskMoney(
                                data.summary.total_pipeline,
                                data.summary.currency
                            )}
                            subline="Unweighted"
                        />
                        <KpiCard
                            label="Won this quarter"
                            value={formatDeskMoney(
                                data.summary.won_amount,
                                data.summary.currency
                            )}
                            subline={`${plural(data.summary.won_deal_count, "deal")} closed`}
                            tone="success"
                        />
                        <KpiCard
                            label="Lost this quarter"
                            value={formatDeskMoney(
                                data.summary.lost_amount,
                                data.summary.currency
                            )}
                            subline={`${plural(data.summary.lost_deal_count, "deal")} lost`}
                            tone="danger"
                        />
                    </div>

                    <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
                        <DeskPanel title="Bookings · 12 months">
                            <BookingsTrendChart
                                data={data.bookings}
                                currency={data.summary.currency}
                            />
                        </DeskPanel>
                        <PipelineByStagePanel
                            stages={data.stages}
                            currency={data.summary.currency}
                        />
                    </div>

                    <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
                        <RepQuotaPanel reps={data.reps} currency={data.summary.currency} />
                        <CloseReasonsPanel reasons={data.closeReasons} />
                    </div>
                </>
            )}
        </div>
    );
}
