/**
 * Future pipeline, waiting deals as a table.
 *
 * Both kinds of waiting live here — parked deals (already in the book, with a
 * recorded stage to resume at) and nurture prospects (real but not yet
 * workable). Each row carries the reason we are waiting and the date the
 * waiting ends. Ordered soonest first within each API response, so anything
 * overdue or due today sits at the top. These are the same two groups the
 * sidebar badge counts, so the page always agrees with its own badge.
 */

import { Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { ICON } from "@/components/layout/sidebar-styles";
import { Button } from "@/components/ui/Button";
import { FilterTabs } from "@/components/ui/FilterTabs";
import { LoadingState } from "@/components/ui/LoadingState";
import { SearchInput } from "@/components/ui/SearchInput";
import { Table, type Column } from "@/components/ui/Table";
import { useDebounce } from "@/hooks/useDebounce";
import {
    formatDeskMoney,
    getParkedDeals,
    getProspects,
    resumeDeal,
    type ParkedDealRow,
    type ProspectRow,
} from "@/services/salesDeskApi";
import { AddProspectDialog } from "./components/AddProspectDialog";
import { DueBadge, UrgencyDot } from "./components/DueBadge";
import { SuccessNotice } from "./components/SuccessNotice";

type FuturePipelineRow =
    | { kind: "parked"; item: ParkedDealRow }
    | { kind: "prospect"; item: ProspectRow };

type FuturePipelineTab = "all" | "parked" | "prospect";

const firstNameOf = (name: string) => name.split(" ")[0];



/** Why a prospect waits; a parked deal shows what it is about. */
const noteOf = (row: FuturePipelineRow) =>
    row.kind === "parked" ? row.item.name : row.item.note;

export default function SalesDeskFuturePipelinePage() {
    const navigate = useNavigate();

    // ?rep= scopes both the cards and the summary line to one owner, the
    // same URL-driven mechanism the pipeline uses for ?deal=.
    const [searchParams] = useSearchParams();
    const repFilter = searchParams.get("rep") ?? undefined;

    const [prospects, setProspects] = useState<ProspectRow[]>([]);
    const [parkedDeals, setParkedDeals] = useState<ParkedDealRow[]>([]);
    const [isCreating, setIsCreating] = useState(false);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const [revision, setRevision] = useState(0);
    const [activeTab, setActiveTab] = useState<FuturePipelineTab>("all");
    const [search, setSearch] = useState("");
    const debouncedSearch = useDebounce(search, 250);

    // The deal a resume call is in flight for, so only its button spins.
    const [resumingId, setResumingId] = useState<string | null>(null);

    const dismissNotice = useCallback(() => setNotice(null), []);

    useEffect(() => {
        let active = true;

        Promise.all([
            getProspects(undefined, repFilter),
            getParkedDeals(repFilter),
        ])
            .then(([rows, parked]) => {
                if (!active) return;
                setProspects(rows);
                setParkedDeals(parked);
                setError(null);
            })
            .catch((err) => {
                if (active)
                    setError(
                        err instanceof Error ? err.message : "Failed to load the future pipeline"
                    );
            })
            .finally(() => {
                if (active) setIsLoading(false);
            });

        return () => {
            active = false;
        };
    }, [repFilter, revision]);

    /**
     * Resume the parked deal at its recorded stage, then follow it into the
     * pipeline — the same hand-off engaging a prospect makes.
     */
    const resumeParkedDeal = useCallback(
        async (deal: ParkedDealRow) => {
            setResumingId(deal.id);
            setError(null);
            try {
                await resumeDeal(deal.id);
                navigate(`/sales-desk/pipeline?deal=${deal.id}`);
            } catch (err) {
                setError(
                    err instanceof Error ? err.message : "Could not resume that deal."
                );
                setResumingId(null);
                // Re-read both lists: a refused resume usually means the deal
                // is no longer parked, so the card itself is stale.
                setRevision((value) => value + 1);
            }
        },
        [navigate]
    );

    const rows = useMemo<FuturePipelineRow[]>(
        () => [
            ...parkedDeals.map((item) => ({ kind: "parked" as const, item })),
            ...prospects.map((item) => ({ kind: "prospect" as const, item })),
        ],
        [parkedDeals, prospects]
    );

    const filteredRows = useMemo(
        () =>
            rows.filter((row) => {
                if (activeTab !== "all" && row.kind !== activeTab) return false;
                if (!debouncedSearch.trim()) return true;

                const query = debouncedSearch.trim().toLowerCase();
                const searchable = [
                    row.item.company,
                    row.kind === "prospect" ? row.item.contact : "",
                    row.item.owner_name,
                    noteOf(row),
                ];
                return searchable.some((value) => value.toLowerCase().includes(query));
            }),
        [activeTab, debouncedSearch, rows]
    );

    const columns = useMemo<Column<FuturePipelineRow>[]>(
        () => [
            {
                key: "company",
                header: "Company",
                className: "w-[190px]",
                render: (row) => (
                    <span className="flex items-center gap-2">
                        <UrgencyDot urgency={row.item.urgency} />
                        <span className="min-w-0">
                            <span
                                className="block max-w-[170px] truncate font-semibold text-sd-ink"
                                title={row.item.company}
                            >
                                {row.item.company}
                            </span>
                            {row.kind === "prospect" && (
                                <span
                                    className="block max-w-[170px] truncate text-xs text-sd-muted"
                                    title={row.item.contact || "No contact"}
                                >
                                    {row.item.contact || "No contact"}
                                </span>
                            )}
                        </span>
                    </span>
                ),
            },
            {
                key: "kind",
                header: "Type",
                className: "w-[120px]",
                render: (row) => (
                    <span className="text-sd-muted">
                        {row.kind === "parked" ? "Parked deal" : "Nurture prospect"}
                    </span>
                ),
            },
            {
                key: "owner",
                header: "Owner",
                className: "w-[140px]",
                render: (row) => (
                    <span className="text-xs text-sd-muted">
                        {firstNameOf(row.item.owner_name)}
                    </span>
                ),
            },
            {
                key: "due",
                header: "Engage on",
                className: "w-[135px]",
                render: (row) => (
                    <DueBadge
                        prospect={{
                            urgency: row.item.urgency,
                            days_until: row.item.days_until,
                            engage_on: row.kind === "parked" ? row.item.parked_until : row.item.engage_on,
                        }}
                        variant="date"
                    />
                ),
            },
            {
                key: "value",
                header: "Est. ARR",
                className: "w-[130px]",
                render: (row) => (
                    <span className="font-medium text-sd-ink">
                        {formatDeskMoney(
                            row.kind === "parked" ? row.item.value : row.item.estimated_arr,
                            row.kind === "parked" ? row.item.billing_currency : undefined
                        )}
                    </span>
                ),
            },
            {
                key: "note",
                header: "Details",
                className: "w-[280px]",
                render: (row) => (
                    <span
                        className="block truncate text-sd-muted"
                        title={noteOf(row)}
                    >
                        {noteOf(row) || "—"}
                    </span>
                ),
            },
        ],
        []
    );

    const openRow = useCallback(
        (row: FuturePipelineRow) => {
            if (row.kind === "parked") {
                if (resumingId === row.item.id) return;
                void resumeParkedDeal(row.item);
                return;
            }
            navigate("/sales-desk/future-pipeline/workspace");
        },
        [navigate, resumingId, resumeParkedDeal]
    );

    return (
        <div className="flex flex-col space-y-4">
            {/* Top Card / Container */}
            <div className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">

                {error && (
                    <div
                        role="alert"
                        className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
                    >
                        {error}
                    </div>
                )}

                {notice && <SuccessNotice message={notice} onDismiss={dismissNotice} />}

                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <FilterTabs
                        tabs={[
                            { key: "all", label: "All", count: rows.length },
                            { key: "parked", label: "Parked", count: parkedDeals.length },
                            { key: "prospect", label: "Nurture", count: prospects.length },
                        ]}
                        activeTab={activeTab}
                        onTabChange={(key) => setActiveTab(key as FuturePipelineTab)}
                    />

                    <div className="flex items-center gap-4 w-full xl:w-auto">
                        <SearchInput
                            placeholder="Search future pipeline"
                            value={search}
                            onSearchChange={setSearch}
                            aria-label="Search future pipeline"
                            className="w-full sm:w-70"
                        />
                        <Button
                            variant="primary"
                            onClick={() => setIsCreating(true)}
                        >
                            <Plus className={ICON} /> Add planned deal
                        </Button>
                    </div>


                </div>

                <div className="overflow-x-auto rounded-b-lg border border-white">
                    {isLoading ? (
                        <div className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">
                            <LoadingState message="Loading the future pipeline..." className="h-64" />
                        </div>
                    ) : (
                        <Table
                            columns={columns}
                            data={filteredRows}
                            rowKey={(row) => `${row.kind}-${row.item.id}`}
                            onRowClick={openRow}
                            className="shadow-sd-card [&_table]:min-w-275"
                            emptyMessage="No future pipeline items planned."
                        />
                    )}
                </div>
            </div>

            <AddProspectDialog
                isOpen={isCreating}
                onClose={() => setIsCreating(false)}
                onCreated={() => {
                    setIsCreating(false);
                    setNotice("Planned deal added — you'll be notified when it's due");
                    setRevision((value) => value + 1);
                }}
            />
        </div>
    );
}
