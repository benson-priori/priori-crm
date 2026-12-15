import { Card } from "@/components/ui/Card";
import { LoadingState } from "@/components/ui/LoadingState";
import { Table } from "@/components/ui/Table";
import { useReportingDate } from "@/hooks/useReportingDate";
import {
     defaultReportPeriod,
     isReportPeriodReady,
     resolveReportPeriod,
     type ReportPeriodFilter,
} from "@/lib/reportUtils";
import { money } from "@/lib/utils";
import {
     getIncomeStatement,
     type IncomeStatement,
     type IncomeStatementLine,
} from "@/services/statementsApi";
import { useEffect, useRef, useState } from "react";
import { OverviewComponent } from "../components/OverviewComponent";

export default function IncomeStatementsPage() {
     const reportingDay = useReportingDate();
     const [period, setPeriod] = useState<ReportPeriodFilter>(() =>
          defaultReportPeriod(reportingDay)
     );
     const [statement, setStatement] = useState<IncomeStatement | null>(null);
     const [isLoading, setIsLoading] = useState(true);
     const [error, setError] = useState<string | null>(null);

     const { dateFrom, dateTo } = resolveReportPeriod(period, reportingDay);
     const periodReady = isReportPeriodReady(period, reportingDay);

     // Stale-response guard: only the latest request may write state.
     const seqRef = useRef(0);
     useEffect(() => {
          if (!periodReady) {
               seqRef.current++;
               setStatement(null);
               setError(null);
               setIsLoading(false);
               return;
          }
          const seq = ++seqRef.current;
          setIsLoading(true);
          setError(null);
          getIncomeStatement({ range: "custom", dateFrom, dateTo })
               .then((data) => {
                    if (seq === seqRef.current) setStatement(data);
               })
               .catch((err) => {
                    if (seq === seqRef.current) {
                         setError(
                              err instanceof Error ? err.message : "Failed to load income statement",
                         );
                    }
               })
               .finally(() => {
                    if (seq === seqRef.current) setIsLoading(false);
               });
     }, [periodReady, dateFrom, dateTo]);

     const buildColumns = (amountClass: string) => [
          {
               key: "number",
               header: "#",
               className: "w-[64px]",
               render: (_item: IncomeStatementLine, index: number) => (
                    <span className="text-gray-800">{index + 1}.</span>
               ),
          },
          {
               key: "label",
               header: "Item/Category",
               render: (item: IncomeStatementLine) => (
                    <span className="text-gray-800">{item.label}</span>
               ),
          },
          {
               key: "documents",
               header: "Documents",
               render: (item: IncomeStatementLine) => (
                    <span className="text-gray-500">{item.transaction_count}</span>
               ),
          },
          {
               key: "amount",
               header: "Amount",
               className: "text-right",
               render: (item: IncomeStatementLine) => (
                    <span className={amountClass}>
                         {money(Number(item.amount))}
                    </span>
               ),
          },
     ];

     const revenueColumns = buildColumns("text-success-600");
     const expenseColumns = buildColumns("text-error-600");

     const sections = statement
          ? [
               {
                    title: "Revenue",
                    section: statement.revenue,
                    columns: revenueColumns,
                    row: "bg-green-25 hover:bg-success-50",
                    total: "text-success-600",
               },
               {
                    title: "Cost of sales",
                    section: statement.cost_of_sales,
                    columns: expenseColumns,
                    row: "bg-red-25 hover:bg-error-50",
                    total: "text-error-600",
               },
               {
                    title: "Operating expenses",
                    section: statement.operating_expenses,
                    columns: expenseColumns,
                    row: "bg-red-25 hover:bg-error-50",
                    total: "text-error-600",
               },
          ]
          : [];

     return (
          <div className="space-y-6">
               <OverviewComponent period={period} onPeriodChange={setPeriod} />

               {error && (
                    <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-red-700">
                         {error}
                    </div>
               )}

               {isLoading ? (
                    <LoadingState message="Loading income statement..." />
               ) : statement ? (
                    <>
                         {sections.map(({ title, section, columns, row, total }) => (
                              <Card key={title} padding="lg" className="relative flex flex-col gap-4 rounded-2xl">
                                   <h4 className="text-sm leading-5 text-gray-900 font-semibold">{title}</h4>
                                   <Table
                                        columns={columns}
                                        data={section.lines}
                                        rowKey={(item) => item.key}
                                        rowClassName={() => row}
                                        footer={
                                             <tfoot>
                                                  <tr className="bg-gray-50 border-t-2 border-gray-200">
                                                       <td colSpan={3} className="p-3 text-base font-bold text-gray-800">
                                                            Total {title.toLowerCase()}
                                                       </td>
                                                       <td className={`p-3 text-base font-bold text-right ${total}`}>
                                                            {money(Number(section.total.amount))}
                                                       </td>
                                                  </tr>
                                             </tfoot>
                                        }
                                        emptyMessage={`No ${title.toLowerCase()} for the selected period.`}
                                        className="border border-gray-200 rounded-xl"
                                   />
                              </Card>
                         ))}
                    </>
               ) : !error ? (
                    <div className="p-4 bg-white border border-gray-200 rounded-2xl text-gray-500">
                         Select both start and end dates to view the custom range.
                    </div>
               ) : null}
          </div>
     );
}
