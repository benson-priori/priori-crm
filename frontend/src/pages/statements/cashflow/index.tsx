import { FilterTabs } from "@/components/ui/FilterTabs";
import { LoadingState } from "@/components/ui/LoadingState";
import { Pagination } from "@/components/ui/Pagination";
import { SearchInput } from "@/components/ui/SearchInput";
import { Table } from "@/components/ui/Table";
import { useReportingDate } from "@/hooks/useReportingDate";
import {
     defaultReportPeriod,
     isReportPeriodReady,
     resolveReportPeriod,
     type ReportPeriodFilter,
} from "@/lib/reportUtils";
import { formatDisplayDate } from "@/lib/utils";
import {
     getCashflow,
     getCashflowCounts,
     type CashflowDirection,
     type CashflowCounts,
     type CashflowEntry,
} from "@/services/statementsApi";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { OverviewComponent } from "../components/OverviewComponent";
import { defaultRowsPerPage } from "@/lib/formats";

const DIRECTIONS: readonly CashflowDirection[] = ["all", "in", "out"];

function isCashflowDirection(value: string): value is CashflowDirection {
     return (DIRECTIONS as readonly string[]).includes(value);
}

/**
 * Ledger amounts are signed by the API (received positive, paid negative);
 * format the magnitude and keep the sign, matching the design.
 */
const formatAmount = (amount: number): string => {
     const formatted = Math.abs(amount).toLocaleString("en-US", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
     });
     return amount < 0 ? `-${formatted}` : formatted;
};

export default function CashflowPage() {
     const navigate = useNavigate();
     const reportingDay = useReportingDate();
     const [period, setPeriod] = useState<ReportPeriodFilter>(() =>
          defaultReportPeriod(reportingDay)
     );
     const [direction, setDirection] = useState<CashflowDirection>("all");

     const [search, setSearch] = useState("");
     const [debouncedSearch, setDebouncedSearch] = useState("");
     const [currentPage, setCurrentPage] = useState(1);
     const [perPage, setPerPage] = useState(defaultRowsPerPage);

     const [entries, setEntries] = useState<CashflowEntry[]>([]);
     const [totalPages, setTotalPages] = useState(1);
     const [counts, setCounts] = useState<CashflowCounts>({ all: 0, cash_in: 0, cash_out: 0 });
     const [isLoading, setIsLoading] = useState(true);
     const [error, setError] = useState<string | null>(null);

     const { dateFrom, dateTo } = resolveReportPeriod(period, reportingDay);
     const periodReady = isReportPeriodReady(period, reportingDay);

     // Debounce search so the ledger query is not hit on every keystroke.
     useEffect(() => {
          const timer = setTimeout(() => setDebouncedSearch(search), 300);
          return () => clearTimeout(timer);
     }, [search]);

     // Ledger window. Stale-response guard: only the latest request may
     // write state, so rapid filter changes never paint out-of-order pages.
     const listSeq = useRef(0);
     useEffect(() => {
          if (!periodReady) {
               listSeq.current++;
               setEntries([]);
               setTotalPages(1);
               setError(null);
               setIsLoading(false);
               return;
          }
          const seq = ++listSeq.current;
          setIsLoading(true);
          setError(null);
          getCashflow({
               period: { range: "custom", dateFrom, dateTo },
               direction,
               search: debouncedSearch || undefined,
               page: currentPage,
               perPage,
          })
               .then((data) => {
                    if (seq !== listSeq.current) return;
                    setEntries(data.items);
                    setTotalPages(data.metadata.total_pages ?? 1);
               })
               .catch((err) => {
                    if (seq !== listSeq.current) return;
                    setError(err instanceof Error ? err.message : "Failed to load cashflow");
               })
               .finally(() => {
                    if (seq === listSeq.current) setIsLoading(false);
               });
     }, [
          periodReady,
          dateFrom,
          dateTo,
          direction,
          debouncedSearch,
          currentPage,
          perPage,
     ]);

     // Tab counts (separate endpoint so the list query never pays a
     // mandatory COUNT). Counts ignore the active tab by design.
     const countsSeq = useRef(0);
     useEffect(() => {
          if (!periodReady) return;
          const seq = ++countsSeq.current;
          getCashflowCounts({
               period: { range: "custom", dateFrom, dateTo },
               search: debouncedSearch || undefined,
          })
               .then((data) => {
                    if (seq === countsSeq.current) setCounts(data);
               })
               .catch((err) => {
                    // Counts are decorative; the list error banner covers failures.
                    console.error("Failed to fetch cashflow counts:", err);
               });
     }, [periodReady, dateFrom, dateTo, debouncedSearch]);

     // Any filter change restarts pagination from the first page.
     useEffect(() => {
          setCurrentPage(1);
     }, [direction, debouncedSearch, dateFrom, dateTo]);

     const handleDirectionChange = useCallback((key: string) => {
          if (isCashflowDirection(key)) setDirection(key);
     }, []);

     const handlePerPageChange = useCallback((value: number) => {
          setPerPage(value);
          setCurrentPage(1);
     }, []);

     const handleRowClick = useCallback(
          (entry: CashflowEntry) => {
               const route = entry.source_type === "invoice" ? "/invoices" : "/expenses";
               navigate(`${route}/${entry.source_id}`);
          },
          [navigate],
     );

     const directionTabs = [
          { key: "all", label: "All", count: counts.all },
          { key: "in", label: "Received", count: counts.cash_in },
          { key: "out", label: "Paid", count: counts.cash_out },
     ];

     const columns = [
          {
               key: "number",
               header: "#",
               className: "w-[64px]",
               render: (_item: CashflowEntry, index: number) => (
                    <span className="text-gray-800">{(currentPage - 1) * perPage + index + 1}.</span>
               ),
          },
          {
               key: "partyName",
               header: "Customer/Vendor",
               render: (item: CashflowEntry) => (
                    <span className="text-gray-800">{item.party_name}</span>
               ),
          },
          {
               key: "reference",
               header: "Reference",
               render: (item: CashflowEntry) => (
                    <span className="text-gray-500">{[item.reference, item.document_reference].filter(Boolean).join(" · ")}</span>
               ),
          },
          {
               key: "category",
               header: "Category",
               render: (item: CashflowEntry) => (
                    <span>{item.direction === "in" ? "Cash in" : item.group}</span>
               ),
          },
          {
               key: "date",
               header: "Date",
               render: (item: CashflowEntry) => (
                    <span className="text-gray-800">{formatDisplayDate(item.date)}</span>
               ),
          },
          {
               key: "amount",
               header: "Amount",
               className: "text-right",
               render: (item: CashflowEntry) => {
                    const amount = Number(item.amount);
                    return (
                         <span className={amount > 0 ? "text-success-600" : "text-error-600"}>
                              {formatAmount(amount)}
                         </span>
                    );
               },
          },
     ];

     return (
          <div className="space-y-6">
               <OverviewComponent period={period} onPeriodChange={setPeriod} />

               {error && (
                    <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-red-700">
                         {error}
                    </div>
               )}

               <div className="flex flex-col xl:flex-row justify-between items-start xl:items-center gap-4">
                    <div className="flex items-center gap-3 flex-wrap">
                         <FilterTabs
                              tabs={directionTabs}
                              activeTab={direction}
                              onTabChange={handleDirectionChange}
                         />
                    </div>

                    <div className="flex items-center gap-4 w-full xl:w-auto">
                         <SearchInput
                              placeholder="Search cashflow"
                              value={search}
                              onSearchChange={setSearch}
                         />
                    </div>
               </div>

               <div className="overflow-x-auto rounded-b-lg border border-white">
                    {isLoading ? (
                         <LoadingState message="Loading cashflow..." />
                    ) : (
                         <Table
                              columns={columns}
                              data={entries}
                              rowKey={(item) => item.id}
                              onRowClick={handleRowClick}
                              emptyMessage={
                                   periodReady
                                        ? "No cashflow entries found for the selected filters."
                                        : "Select both start and end dates to view the custom range."
                              }
                         />
                    )}
               </div>

               <div className="py-3 px-4 border border-gray-200 mt-auto bg-white rounded-2xl ">
                    <Pagination
                         currentPage={currentPage}
                         totalPages={totalPages}
                         perPage={perPage}
                         onPageChange={setCurrentPage}
                         onPerPageChange={handlePerPageChange}
                    />
               </div>
          </div>
     );
}
