/**
 * Pipeline, compact view.
 *
 * One row per deal with full annual and weighted values, filtered by status.
 * It answers what is in the book and what it is worth, without the activity
 * signals and workflow controls of the workspace. Following a row opens that
 * deal in the workspace.
 */

import { Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { ICON } from "@/components/layout/sidebar-styles";
import { Button } from "@/components/ui/Button";
import { StageChip } from "@/components/ui/Chip";
import { FilterTabs } from "@/components/ui/FilterTabs";
import { LoadingState } from "@/components/ui/LoadingState";
import { Table, type Column } from "@/components/ui/Table";
import {
    advanceDeal,
    closeDeal,
    formatDeskMoney,
    getDealDetail,
    getPipelineDeals,
    logDealActivity,
    moveDealToFuturePipeline,
    type DealDetail,
    type DealStatus,
    type PipelineDeal,
} from "@/services/salesDeskApi";
import { AddDealDialog } from "./components/AddDealDialog";
import { DealDrawer } from "./components/DealDrawer";

/** Tab keys are strings because FilterTabs is key-agnostic. */
type StatusTabKey = "all" | DealStatus;

const STATUS_TAB_LABELS: Array<{ key: StatusTabKey; label: string }> = [
    { key: "all", label: "All" },
    { key: "open", label: "Open" },
    { key: "won", label: "Won" },
    { key: "lost", label: "Lost" },
];

/** First name only, since the column is narrow and the avatar disambiguates. */
const firstNameOf = (name: string) => name.split(" ")[0];

/*
 * Desk-density overrides for the shared Table. A column's `className` lands on
 * both its `th` and its `td`, so header-only tweaks ride on the wrapper.
 */
const CELL_CLASS = "";

export default function SalesDeskPipelinePage() {
    const [searchParams, setSearchParams] = useSearchParams();
    const selectedDealId = searchParams.get("deal");

    const [deals, setDeals] = useState<PipelineDeal[]>([]);
    const [detail, setDetail] = useState<DealDetail | null>(null);
    const [tab, setTab] = useState<StatusTabKey>("all");
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [isAddingDeal, setIsAddingDeal] = useState(false);

    // Bumped after a deal is added so the list re-reads from the server.
    const [revision, setRevision] = useState(0);
    const refresh = useCallback(() => setRevision((value) => value + 1), []);

    useEffect(() => {
        let active = true;

        getPipelineDeals()
            .then((rows) => {
                if (active) setDeals(rows);
            })
            .catch((err) => {
                if (active)
                    setError(err instanceof Error ? err.message : "Failed to load the pipeline");
            })
            .finally(() => {
                if (active) setIsLoading(false);
            });

        return () => {
            active = false;
        };
    }, [revision]);

    useEffect(() => {
        if (selectedDealId === null) {
            setDetail(null);
            return;
        }

        let active = true;
        getDealDetail(selectedDealId)
            .then((next) => {
                if (active) setDetail(next);
            })
            .catch(() => {
                if (active) setDetail(null);
            });

        return () => {
            active = false;
        };
    }, [selectedDealId, revision]);

    const selectDeal = useCallback(
        (dealId: string | null) => {
            setSearchParams(
                (params) => {
                    if (dealId === null) params.delete("deal");
                    else params.set("deal", dealId);
                    return params;
                },
                { replace: dealId === null }
            );
        },
        [setSearchParams]
    );

    const tabs = STATUS_TAB_LABELS.map((entry) => ({
        ...entry,
        count:
            entry.key === "all"
                ? deals.length
                : deals.filter((deal) => deal.status === entry.key).length,
    }));

    const rows = deals.filter((deal) => (tab === "all" ? true : deal.status === tab));

    const columns = useMemo<Column<PipelineDeal>[]>(
        () => [
            {
                key: "company",
                header: "Company",
                className: CELL_CLASS,
                render: (deal) => (
                    <span className="font-medium text-sd-ink">{deal.company_name}</span>
                ),
            },
            {
                key: "product",
                header: "Product",
                className: CELL_CLASS,
                render: (deal) => <span className="text-sd-muted">{deal.product}</span>,
            },
            {
                key: "seats",
                header: "Seats",
                className: CELL_CLASS,
                render: (deal) => <span className="text-sd-ink">{deal.seats}</span>,
            },
            {
                key: "value",
                header: "Value (ARR)",
                className: CELL_CLASS,
                render: (deal) => (
                    <span className="font-medium text-sd-ink">
                        {formatDeskMoney(deal.value, deal.billing_currency)}
                    </span>
                ),
            },
            {
                key: "weighted",
                header: "Weighted",
                className: CELL_CLASS,
                render: (deal) => (
                    <span className="text-sd-muted">
                        {deal.weighted_value === null
                            ? "—"
                            : formatDeskMoney(deal.weighted_value, deal.billing_currency)}
                    </span>
                ),
            },
            {
                key: "stage",
                header: "Stage",
                className: CELL_CLASS,
                render: (deal) => <StageChip label={deal.stage_label} />,
            },
            {
                key: "owner",
                header: "Owner",
                className: CELL_CLASS,
                render: (deal) => <span className="text-sd-muted">{firstNameOf(deal.owner_name)}</span>
            },
        ],
        []
    );

    /** Run a write, then re-read the page from the mutated store. */
    const afterWrite = useCallback(
        async (action: Promise<unknown>) => {
            await action;
            refresh();
        },
        [refresh]
    );

    return (
        <div className="flex flex-col h-full space-y-6 font-sans">
            {error && (
                <div className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                    {error}
                </div>
            )}

            <div className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">
                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <FilterTabs
                        tabs={tabs}
                        activeTab={tab}
                        onTabChange={(key) => setTab(key as StatusTabKey)}
                    />
                    <Button
                        className="ml-auto h-control"
                        variant="primary"
                        onClick={() => setIsAddingDeal(true)}
                    >
                        <Plus className={ICON} /> Add deal
                    </Button>
                </div>

                <div className="overflow-x-auto rounded-b-lg border border-white">
                    {isLoading ? (
                        <LoadingState message="Loading the pipeline..." />
                    ) : (
                        <Table
                            columns={columns}
                            data={rows}
                            rowKey={(deal) => String(deal.id)}
                                onRowClick={(deal) => selectDeal(deal.id)}
                                className="shadow-sd-card"
                            emptyMessage="No deals match this filter."
                        />

                    )}
                </div>
            </div>

            <AddDealDialog
                isOpen={isAddingDeal}
                onClose={() => setIsAddingDeal(false)}
                onCreated={() => {
                    setIsAddingDeal(false);
                    /*
                     * A new deal is open, so a status tab left on Won or Lost
                     * would hide it and the write would look like it failed.
                     */
                    setTab("all");
                    refresh();
                }}
            />

            {detail && selectedDealId && (
                <DealDrawer
                    // Keep the current panel visible while the next detail
                    // loads, then remount so draft state cannot cross deals.
                    key={detail.deal.id}
                    detail={detail}
                    onClose={() => selectDeal(null)}
                    onLogActivity={(note) => afterWrite(logDealActivity(detail.deal.id, note))}
                    onAdvance={(note) => afterWrite(advanceDeal(detail.deal.id, note))}
                    onCloseDeal={(outcome, reason, note) =>
                        afterWrite(closeDeal(detail.deal.id, outcome, reason, note))
                    }
                    onMoveToFuture={async (note) => {
                        /*
                         * Parking goes through the same afterWrite re-read
                         * closing uses (finding 08: the stage strip and rep
                         * cards kept pre-park figures). The refresh is issued
                         * before the drawer-closing navigation rather than
                         * behind it, so the scoreboard re-fetch can never be
                         * lost to the URL transition that unmounts the drawer.
                         */
                        await afterWrite(moveDealToFuturePipeline(detail.deal.id, note));
                        selectDeal(null);
                    }}
                />
            )}
        </div>
    );
}
