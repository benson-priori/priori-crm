import type { ReactNode } from "react";

import { SegmentedControl } from "@/components/ui/Tabs";
import type { useReportChoice } from "@/hooks/useReportChoice";
import { viewOf, type ReportView } from "@/lib/reports/views";

/** The tables of a report, one at a time. */
export function ReportViews({
  report,
  views,
  note,
}: {
  report: Pick<ReturnType<typeof useReportChoice>, "filter" | "setFilters">;
  views: readonly ReportView[];
  note?: ReactNode;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <SegmentedControl
        label="Table"
        options={views}
        value={viewOf(report, views)}
        onChange={(view) =>
          // The search and the status were of the other table.
          report.setFilters({
            view: view === views[0]?.value ? undefined : view,
            status: undefined,
            search: undefined,
          })
        }
      />
      {note && <span className="text-xs text-muted">{note}</span>}
    </div>
  );
}
