import { Select } from "@/components/ui/Inputs";
import type { List } from "@/hooks/useList";
import { periodDates, periodOf, PERIODS, type Period } from "@/lib/periods";
import { useOrganisation } from "@/providers/organisation-context";

const OWN = "own";

/** Sets both dates of a list at once. The dates beside it can still change. */
export function PeriodFilter<T>({ list }: { list: List<T> }) {
  const { context } = useOrganisation();
  const today = context.reportingDate;
  const { fiscalYearStartMonth: firstMonth } = context.locale;
  const from = list.filter("dateFrom");
  const to = list.filter("dateTo");
  const chosen = periodOf(from, to, today, firstMonth) ?? (from || to ? OWN : "");
  return (
    <Select
      aria-label="Period"
      value={chosen}
      onChange={(event) =>
        list.setFilters(
          event.target.value
            ? periodDates(event.target.value as Period, today, firstMonth)
            : { dateFrom: undefined, dateTo: undefined }
        )
      }
      className="max-md:grow"
    >
      <option value="">All dates</option>
      {PERIODS.map(({ value, label }) => (
        <option key={value} value={value}>
          {label}
        </option>
      ))}
      {chosen === OWN && (
        <option value={OWN} disabled>
          Own dates
        </option>
      )}
    </Select>
  );
}
