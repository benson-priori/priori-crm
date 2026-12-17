import type { ReactNode } from "react";

import { PartyFilter } from "@/components/documents/PartyFilter";
import { ReportFiles } from "@/components/reports/ReportFiles";
import { ReportToolbar } from "@/components/reports/ReportToolbar";
import { DateText } from "@/components/ui/Figures";
import { PageHeader } from "@/components/ui/Page";
import { FormError, ResourceView } from "@/components/ui/States";
import type { Report } from "@/hooks/useReport";
import { cn } from "@/lib/cn";
import type { ReportPeriod } from "@/services/reports";

/**
 * What every report has around its figures: the title and files, the period
 * and currency, and the states while it loads or fails.
 */
export function ReportFrame<
  T extends { period: ReportPeriod; currency: string },
>({
  report,
  title,
  description,
  party,
  actions,
  tabs,
  children,
}: {
  report: Report<T>;
  title: string;
  description: string;
  /** It can be narrowed to one of these. */
  party?: "customer" | "vendor";
  /** Beside the files, such as a menu. */
  actions?: ReactNode;
  /** Other reports that belong with it. */
  tabs?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  const { loaded, shown, refreshing, problem, path, exact } = report;
  const period = shown?.period;
  return (
    <>
      <PageHeader
        title={title}
        description={description}
        actions={
          <>
            <ReportFiles
              path={path}
              query={exact}
              title={title}
              disabled={refreshing}
            />
            {actions}
          </>
        }
      />
      {tabs}
      <ReportToolbar state={report} period={period}>
        {party && <PartyFilter party={party} list={report} />}
      </ReportToolbar>
      {problem && (
        <div className="mb-4">
          <FormError message={problem} />
        </div>
      )}
      {shown && period && !loaded.error ? (
        <div
          aria-busy={refreshing}
          className={cn("transition-opacity", refreshing && "opacity-60")}
        >
          <p className="mb-3 flex flex-wrap gap-x-2 text-sm text-muted">
            <span className="font-medium text-head">
              <DateText value={period.date_from} /> to{" "}
              <DateText value={period.date_to} />
            </span>
            {period.compare_from && (
              <span>
                compared with <DateText value={period.compare_from} /> to{" "}
                <DateText value={period.compare_to} />
              </span>
            )}
          </p>
          {children(shown)}
        </div>
      ) : (
        !problem && (
          <div className="rounded-card bg-surface shadow-card">
            <ResourceView resource={loaded}>{() => null}</ResourceView>
          </div>
        )
      )}
    </>
  );
}
