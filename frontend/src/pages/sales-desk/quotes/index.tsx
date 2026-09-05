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
import { LoadingState } from "@/components/ui/LoadingState";
import { Table, type Column } from "@/components/ui/Table";
import { formatDate } from "@/lib/utils";
import {
    formatDeskMoney,
    formatQuoteMoney,
    getPriceList,
    getQuoteList,
    type PriceListRow,
    type QuoteRow,
} from "@/services/salesDeskApi";

const CELL_CLASS = "";
const PRICE_COLUMNS: Column<PriceListRow>[] = [
    {
        key: "name",
        header: "Product",
        className: CELL_CLASS,
        render: (row) => <span className="text-sd-ink">{row.name}</span>,
    },
    {
        key: "monthly",
        header: "Monthly / seat",
        className: CELL_CLASS,
        render: (row) => (
            <span className="text-sd-muted">
                {formatQuoteMoney(row.monthly_per_seat, "USD")}
            </span>
        ),
    },
    {
        key: "annual",
        header: "Annual / seat",
        className: CELL_CLASS,
        render: (row) => (
            <span className="text-sd-muted">
                {formatQuoteMoney(row.annual_per_seat, "USD")}
            </span>
        ),
    },
    {
        key: "arr",
        header: "10-seat ARR",
        className: CELL_CLASS,
        render: (row) => (
            <span className="font-bold text-sd-ink">{formatDeskMoney(row.ten_seat_arr)}</span>
        ),
    },
];

export default function SalesDeskQuotesPage() {
    const navigate = useNavigate();

    const [quotes, setQuotes] = useState<QuoteRow[]>([]);
    const [priceList, setPriceList] = useState<PriceListRow[]>([]);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    // Both tables load together: the catalogue is the org's own price list, so
    // it is read from the settings API rather than held as a reference table.
    useEffect(() => {
        let active = true;

        Promise.all([getQuoteList(), getPriceList()])
            .then(([quoteRows, priceRows]) => {
                if (active) {
                    setQuotes(quoteRows);
                    setPriceList(priceRows);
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
                    className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
                >
                    {error}
                </div>
            )}

            <section className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">
                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <h2 className="text-[16px] font-semibold tracking-normal leading-7.5 text-content-primary">
                        Active quotes
                    </h2>
                    <Button
                        variant="primary"
                        onClick={() => navigate("/sales-desk/quotes/new")}
                    >
                        <Plus className={ICON} /> New Quote
                    </Button>
                </div>
                <div className="overflow-x-auto rounded-b-lg">
                    {isLoading ? (
                        <LoadingState message="Loading quotes..." />
                ) : (
                    <Table
                        columns={quoteColumns}
                        data={quotes}
                        rowKey={(quote) => quote.id}
                            onRowClick={() => navigate("/sales-desk/quotes/new")}
                        emptyMessage="No quotes raised yet."
                    />
                    )}
                </div>
            </section>


            <section className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">
                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <h2 className="text-[16px] font-semibold tracking-normal leading-7.5 text-content-primary">
                        Product catalogue · list prices (USD/seat/month)
                    </h2>
                </div>
                {isLoading ? (
                    <LoadingState message="Loading the price list..." className="h-40" />
                ) : (
                    <Table
                        columns={PRICE_COLUMNS}
                        data={priceList}
                            rowKey={(row) => row.name}
                        emptyMessage="No products in the catalogue."
                    />
                )}
            </section>
        </div>
    );
}
