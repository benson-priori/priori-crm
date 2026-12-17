import type { ReactNode } from "react";

import { CurrencySwitch } from "@/components/ui/CurrencySwitch";
import { Input, Options, Select } from "@/components/ui/Inputs";
import type { useReportChoice } from "@/hooks/useReportChoice";
import {
  COMPARISONS,
  RANGES,
  type Comparison,
  type ReportRange,
} from "@/lib/reports/choice";
import { useOrganisation } from "@/providers/organisation-context";
import type { ReportPeriod } from "@/services/reports";

/** The period, what it is compared with and the currency of a report. */
export function ReportToolbar({
  state: { choice, choose },
  period,
  children,
}: {
  state: ReturnType<typeof useReportChoice>;
  /** The days of the report on the screen. */
  period: ReportPeriod | undefined;
  /** More filters, such as the customer. */
  children?: ReactNode;
}) {
  const { context } = useOrganisation();
  const custom = choice.range === "custom";
  // The dates of the period in use, to start from when one is changed.
  const dateFrom = custom ? choice.dateFrom : (period?.date_from ?? "");
  const dateTo = custom ? choice.dateTo : (period?.date_to ?? "");
  const date = (name: "dateFrom" | "dateTo", label: string, edges: object) => (
    <Input
      type="date"
      aria-label={label}
      value={name === "dateFrom" ? dateFrom : dateTo}
      {...edges}
      onChange={({ target: { value } }) =>
        choose({ range: "custom", dateFrom, dateTo, [name]: value })
      }
    />
  );
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <Select
        aria-label="Period"
        className="max-md:grow"
        value={choice.range}
        onChange={({ target: { value } }) =>
          choose({ range: value as ReportRange, dateFrom, dateTo })
        }
      >
        <Options options={RANGES} />
      </Select>
      <div className="flex items-center gap-1.5 text-xs text-muted max-md:w-full">
        {date("dateFrom", "From", { max: dateTo || context.reportingDate })}
        to
        {date("dateTo", "To", {
          min: dateFrom || undefined,
          max: context.reportingDate,
        })}
      </div>
      <Select
        aria-label="Compare with"
        className="max-md:grow"
        value={choice.compare}
        onChange={({ target: { value } }) =>
          choose({ compare: value as Comparison })
        }
      >
        <Options options={COMPARISONS} />
      </Select>
      {children}
      <div className="md:ms-auto">
        <CurrencySwitch
          value={choice.currency}
          onChange={(currency) => choose({ currency })}
        />
      </div>
    </div>
  );
}
