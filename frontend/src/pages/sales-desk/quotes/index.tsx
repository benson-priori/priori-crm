/**
 * Quotes and pricing.
 *
 * Two tables on one screen: what has been quoted, and what the catalogue says
 * it should cost. Quote totals are shown in USD equivalent regardless of the
 * currency each was written in, so the column compares like with like.
 */

import { Plus } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ICON } from "@/components/layout/sidebar-styles";
import { Button } from "@/components/ui/Button";
import { CurrencyChip, StatusChip } from "@/components/ui/Chip";
import { FilterTabs } from "@/components/ui/FilterTabs";
import { LoadingState } from "@/components/ui/LoadingState";
import { Pagination } from "@/components/ui/Pagination";
import { SearchInput } from "@/components/ui/SearchInput";
import { Table, type Column } from "@/components/ui/Table";
import { formatDate } from "@/lib/utils";
import {
    formatQuoteMoney,
    getQuoteList,
    type QuoteRow,
    type QuoteStatus,
} from "@/services/salesDeskApi";

const CELL_CLASS = "";
const PER_PAGE_DEFAULT = 10;
const QUOTE_STATUS_TABS: Array<{ key: "all" | QuoteStatus; label: string }> = [
    { key: "all", label: "All" },
    { key: "Draft", label: "Draft" },
    { key: "Pending", label: "Pending" },
    { key: "Synced", label: "Synced" },
];
export default function SalesDeskQuotesPage() {
    const navigate = useNavigate();

    const [quotes, setQuotes] = useState<QuoteRow[]>([]);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [activeTab, setActiveTab] = useState<"all" | QuoteStatus>("all");
    const [search, setSearch] = useState("");
    const [currentPage, setCurrentPage] = useState(1);
    const [perPage, setPerPage] = useState(PER_PAGE_DEFAULT);

    useEffect(() => {
        let active = true;

        getQuoteList()
            .then((quoteRows) => {
                if (active) {
                    setQuotes(quoteRows);
                    setError(null);
                }
            })
            .catch((err) => {
                if (active) setError(err instanceof Error ? err.message : "Failed to load quotes");
            })
            .finally(() => {
                if (active) setIsLoading(false);
            });

        return () => {
            active = false;
        };
    }, []);

    const tabs = useMemo(
        () =>
            QUOTE_STATUS_TABS.map((tab) => ({
                ...tab,
                count:
                    tab.key === "all"
                        ? quotes.length
                        : quotes.filter((quote) => quote.status === tab.key).length,
            })),
        [quotes]
    );

    const filteredQuotes = useMemo(() => {
        const query = search.trim().toLowerCase();
        return quotes.filter((quote) => {
            if (activeTab !== "all" && quote.status !== activeTab) return false;
            if (!query) return true;
            return [quote.quote_number, quote.company_name, quote.profile_code]
                .join(" ")
                .toLowerCase()
                .includes(query);
        });
    }, [activeTab, quotes, search]);

    const totalPages = Math.max(1, Math.ceil(filteredQuotes.length / perPage));
    const paginatedQuotes = filteredQuotes.slice(
        (currentPage - 1) * perPage,
        currentPage * perPage
    );

    const quoteColumns = useMemo<Column<QuoteRow>[]>(
        () => [
            {
                key: "id",
                header: "Quote ID",
                className: CELL_CLASS,
                render: (quote) => (
                    <span className="font-medium text-gray-800 max-w-50 truncate block">
                        {quote.quote_number}
                    </span>
                ),
            },
            {
                key: "company",
                header: "Company",
                className: CELL_CLASS,
                render: (quote) => (
                    <span className="text-gray-500 truncate block">{quote.company_name}</span>
                ),
            },
            {
                key: "date",
                header: "Date",
                className: CELL_CLASS,
                render: (quote) => (
                    <span className="text-gray-800 font-medium">{formatDate(quote.issued_on, "chip")}</span>
                ),
            },
            {
                key: "profile",
                header: "Profile",
                className: CELL_CLASS,
                render: (quote) => (
                    <span className="font-mono text-xs text-sd-muted">
                        {quote.profile_code}
                    </span>
                ),
            },
            {
                key: "currency",
                header: "Currency",
                className: CELL_CLASS,
                render: (quote) => <CurrencyChip currency={quote.currency} />,
            },
            {
                key: "total",
                header: "Total (USD eq.)",
                className: CELL_CLASS,
                render: (quote) => (
                    <span className="text-gray-600 tabular-nums">
                        {formatQuoteMoney(quote.total_usd, "USD")}
                    </span>
                ),
            },
            {
                key: "status",
                header: "Status",
                className: CELL_CLASS,
                render: (quote) => <StatusChip status={quote.status} />,
            },
        ],
        []
    );

    return (
        <div className="flex flex-col h-full space-y-6 font-sans">
            {error && (
                <div
                    role="alert"
                    className="p-4 bg-red-50 border border-red-200 rounded-lg text-danger">
                    {error}
                </div>
            )}

            {/* Main Table Card */}
            <div className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">

                {/* Actions Bar */}
                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <FilterTabs
                        tabs={tabs}
                        activeTab={activeTab}
                        onTabChange={(key) => {
                            setActiveTab(key as "all" | QuoteStatus);
                            setCurrentPage(1);
                        }}
                    />
                    <div className="flex items-center gap-4 w-full xl:w-auto">
                        <SearchInput
                            placeholder="Search quotes"
                            value={search}
                            onSearchChange={(value) => {
                                setSearch(value);
                                setCurrentPage(1);
                            }}
                            className="w-full sm:w-70"
                        />
                        {/* <Button
                                        variant="outline-secondary"
                                        onClick={() => void handleExport()}
                                        disabled={isExporting}
                                    >
                                        <Download  className={ICON} /> {isExporting ? "Exporting..." : "Export Excel"}
                                    </Button> */}
                        <Button variant="primary" onClick={() => navigate("/sales-desk/quotes/new")}>
                            <Plus className={ICON} /> Create Quote
                        </Button>
                    </div>
                </div>

                <div className="overflow-x-auto rounded-b-lg border border-white">
                    {isLoading ? (
                        <LoadingState message="Loading invoices..." />
                    ) : (
                        <Table
                            columns={quoteColumns}
                                data={paginatedQuotes}
                                rowKey={(quote) => quote.id}
                            onRowClick={() => navigate("/sales-desk/quotes/new")}
                                emptyMessage="No quotes raised yet."
                            />
                    )}
                </div>
            </div>

            {/* Pagination Footer */}
            <div className="py-3 px-4 border border-gray-200 mt-auto bg-white rounded-2xl ">
                <Pagination
                    currentPage={currentPage}
                    totalPages={totalPages}
                    perPage={perPage}
                    onPageChange={setCurrentPage}
                    onPerPageChange={(value) => {
                        setPerPage(value);
                        setCurrentPage(1);
                    }}
                />
            </div>
        </div>
    );
}
