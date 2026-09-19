/**
 * Products.
 *
 * The product catalogue used by Sales Desk quoting. Product mutations are not
 * exposed by the current API yet, so this screen is intentionally read-only
 * until the product-management endpoints are available.
 */

import { useEffect, useState } from "react";

import { LoadingState } from "@/components/ui/LoadingState";
import { Table, type Column } from "@/components/ui/Table";
import {
    formatDeskMoney,
    formatQuoteMoney,
    getPriceList,
    type PriceListRow,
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

export default function SalesDeskProductsPage() {
    const [priceList, setPriceList] = useState<PriceListRow[]>([]);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        let active = true;

        getPriceList()
            .then((priceRows) => {
                if (active) {
                    setPriceList(priceRows);
                    setError(null);
                }
            })
            .catch((err) => {
                if (active) setError(err instanceof Error ? err.message : "Failed to load products");
            })
            .finally(() => {
                if (active) setIsLoading(false);
            });

        return () => {
            active = false;
        };
    }, []);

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
                        Product catalogue
                    </h2>
                </div>
                <div className="overflow-x-auto rounded-b-lg">
                    {isLoading ? (
                        <LoadingState message="Loading products..." />
                    ) : (
                        <Table
                            columns={PRICE_COLUMNS}
                            data={priceList}
                            rowKey={(row) => row.name}
                            emptyMessage="No products in the catalogue."
                        />
                    )}
                </div>
            </section>
        </div>
    );
}
