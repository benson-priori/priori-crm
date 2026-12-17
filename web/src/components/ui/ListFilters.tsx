/** The filters above a list. They are kept in the address by `useList`. */
import type { ReactNode } from "react";

import { Input, SearchInput, Select } from "@/components/ui/Inputs";
import { SegmentedControl } from "@/components/ui/Tabs";
import type { Filters } from "@/hooks/useFilters";
import type { List } from "@/hooks/useList";
import { DATE_FILTERS } from "@/lib/filters";
import { useOrganisation } from "@/providers/organisation-context";

export interface FilterTab {
  /** Empty for "All". */
  value: string;
  label: string;
  count?: number | undefined;
}

const SEVERAL = "several";

export function ListToolbar<T>({
  list,
  searchLabel,
  tabs,
  tabName = "status",
  tabsLabel = "Status",
  children,
}: {
  list: List<T>;
  searchLabel: string;
  tabs?: readonly FilterTab[];
  /** The query parameter the tabs set. */
  tabName?: string;
  tabsLabel?: string;
  /** More filters. */
  children?: ReactNode;
}) {
  // No tab is open when the list is of several statuses at once.
  const byStatus = tabName === "status";
  const several = byStatus && list.filterValues("statuses").length > 0;
  return (
    <div className="mb-3 flex flex-col gap-2.5">
      {tabs && (
        <SegmentedControl
          label={tabsLabel}
          value={several ? SEVERAL : (list.filter(tabName) ?? "")}
          onChange={(value) =>
            list.setFilters({
              [tabName]: value,
              ...(byStatus && { statuses: undefined }),
            })
          }
          options={tabs.map(({ count, ...tab }) =>
            count === undefined ? tab : { ...tab, count }
          )}
        />
      )}
      <div className="flex flex-wrap items-center gap-2">
        <SearchInput
          label={searchLabel}
          value={list.search}
          onChange={list.setSearch}
        />
        {children}
      </div>
    </div>
  );
}

/** Shown once the organisation uses more than one currency. */
export function CurrencyFilter<T>({ list }: { list: List<T> }) {
  const { context } = useOrganisation();
  if (context.allCurrencies.length < 2) return null;
  return (
    <FilterSelect
      list={list}
      name="currency"
      label="Currency"
      all="All currencies"
      options={context.allCurrencies.map((code) => ({
        value: code,
        label: code,
      }))}
    />
  );
}

export function FilterSelect({
  list,
  name,
  label,
  all,
  options,
}: {
  list: Filters;
  name: string;
  label: string;
  /** The choice that does not narrow anything. */
  all: string;
  options: readonly { value: string; label: string }[];
}) {
  return (
    <Select
      aria-label={label}
      value={list.filter(name) ?? ""}
      onChange={(event) => list.setFilters({ [name]: event.target.value })}
      className="max-md:grow"
    >
      <option value="">{all}</option>
      {options.map(({ value, label: text }) => (
        <option key={value} value={value}>
          {text}
        </option>
      ))}
    </Select>
  );
}

export function DateFilter<T>({ list }: { list: List<T> }) {
  const [from, to] = DATE_FILTERS.map((name) => list.filter(name) ?? "");
  return (
    <div className="flex items-center gap-1.5 text-xs text-muted max-md:w-full">
      <Input
        type="date"
        aria-label="From"
        value={from}
        max={to || undefined}
        onChange={(event) => list.setFilters({ dateFrom: event.target.value })}
      />
      to
      <Input
        type="date"
        aria-label="To"
        value={to}
        min={from || undefined}
        onChange={(event) => list.setFilters({ dateTo: event.target.value })}
      />
    </div>
  );
}
