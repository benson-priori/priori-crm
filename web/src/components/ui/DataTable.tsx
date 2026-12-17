import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "@/components/ui/States";
import type { List } from "@/hooks/useList";
import type { Selection } from "@/hooks/useSelection";
import { cn } from "@/lib/cn";
import { errorMessage } from "@/lib/errors";

export interface Column<T> {
  /** Unique in the table. */
  key: string;
  header: string;
  cell: (row: T) => ReactNode;
  /** Amounts and counts line up on the right. */
  align?: "end";
  /** On phones a row is a card: leave this out of it. */
  hideOnPhone?: boolean;
  /** What every row adds up to, also those on other pages. Shown below them. */
  total?: ReactNode;
}

interface DataTableProps<T> {
  /** What the table lists, read out to screen readers. */
  label: string;
  columns: readonly Column<T>[];
  rows: readonly T[];
  rowKey: (row: T) => string;
  /** Makes the whole row open this address. The first column is the link. */
  rowLink?: (row: T) => string;
  /** The `⋯` menu at the end of the row. */
  actions?: (row: T) => ReactNode;
  /** A box to tick on each row (`useSelection`), to do one thing to several. */
  selection?: Selection | undefined;
  /** Names a row for its box, as in "Select INV-0005". */
  rowName?: (row: T) => string;
  /** Marks rows that need attention, such as overdue ones. */
  flagged?: (row: T) => boolean;
  /** Newer rows are on their way. */
  refreshing?: boolean;
}

/**
 * Rows and columns. At 720px and below each row becomes a card: the first
 * column is its title and the others show their header beside the value.
 * The roles keep it a table for screen readers when it is drawn as cards.
 */
export function DataTable<T>({
  label,
  columns,
  rows,
  rowKey,
  rowLink,
  actions,
  selection,
  rowName,
  flagged,
  refreshing = false,
}: DataTableProps<T>) {
  return (
    <div className="overflow-x-auto rounded-card bg-surface shadow-card">
      <table
        role="table"
        aria-label={label}
        aria-busy={refreshing}
        className={cn(
          "w-full border-collapse text-base transition-opacity max-md:block",
          refreshing && "opacity-60"
        )}
      >
        <thead role="rowgroup" className="max-md:sr-only">
          <tr role="row" className="table-head border-b border-line">
            {selection && (
              <th role="columnheader" scope="col" className="w-0 ps-4">
                <SelectBox
                  label="Select every row on this page"
                  checked={selection.all}
                  partly={selection.some}
                  onChange={selection.toggleAll}
                />
              </th>
            )}
            {columns.map((column) => (
              <th
                key={column.key}
                role="columnheader"
                scope="col"
                className={cn(
                  "px-4 py-2.5 whitespace-nowrap",
                  column.align === "end" ? "text-end" : "text-start"
                )}
              >
                {column.header}
              </th>
            ))}
            {actions && (
              <th role="columnheader" scope="col" className="w-0 px-4">
                <span className="sr-only">Actions</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody role="rowgroup" className="max-md:block">
          {rows.map((row) => (
            <tr
              key={rowKey(row)}
              role="row"
              className={cn(
                "relative border-b border-line last:border-0 max-md:grid max-md:grid-cols-[minmax(0,1fr)_auto] max-md:gap-x-3 max-md:gap-y-1 max-md:p-3.5",
                selection && "max-md:ps-11",
                rowLink && "hover:bg-hover",
                flagged?.(row) && "shadow-[inset_3px_0_0_var(--color-bad)]"
              )}
            >
              {selection && (
                // Above the link that covers the row.
                <td
                  role="cell"
                  className="relative z-1 w-0 ps-4 align-middle max-md:absolute max-md:start-0 max-md:top-3.5 max-md:ps-3.5"
                >
                  <SelectBox
                    label={`Select ${rowName?.(row) ?? "this row"}`}
                    checked={selection.has(rowKey(row))}
                    onChange={() => selection.toggle(rowKey(row))}
                  />
                </td>
              )}
              {columns.map((column, index) => (
                <td
                  key={column.key}
                  role="cell"
                  className={cn(
                    "px-4 py-3 align-middle compact:py-2 max-md:p-0 compact:max-md:p-0",
                    column.align === "end" && "figures md:text-end",
                    column.hideOnPhone && "max-md:hidden",
                    index === 0
                      ? "font-medium text-head"
                      : "max-md:col-span-full max-md:flex max-md:justify-between max-md:gap-3"
                  )}
                >
                  {index > 0 && (
                    <span aria-hidden className="text-xs text-muted md:hidden">
                      {column.header}
                    </span>
                  )}
                  {index === 0 && rowLink ? (
                    // The link covers the row; what sits above it stays usable.
                    <Link
                      to={rowLink(row)}
                      className="after:absolute after:inset-0 hover:text-accent"
                    >
                      {column.cell(row)}
                    </Link>
                  ) : (
                    column.cell(row)
                  )}
                </td>
              ))}
              {actions && (
                <td
                  role="cell"
                  className="relative w-0 px-4 text-end max-md:col-start-2 max-md:row-start-1 max-md:w-auto max-md:p-0"
                >
                  {actions(row)}
                </td>
              )}
            </tr>
          ))}
        </tbody>
        <TableTotals
          columns={columns}
          selection={Boolean(selection)}
          actions={Boolean(actions)}
        />
      </table>
    </div>
  );
}

/** The last row, for columns that have a total. */
function TableTotals<T>({
  columns,
  selection,
  actions,
}: {
  columns: readonly Column<T>[];
  selection: boolean;
  actions: boolean;
}) {
  if (columns.every(({ total }) => total === undefined)) return null;
  return (
    <tfoot role="rowgroup" className="max-md:block">
      <tr
        role="row"
        className="border-t border-line bg-band font-semibold text-head max-md:grid max-md:gap-y-1 max-md:p-3.5"
      >
        {selection && <td role="cell" className="max-md:hidden" />}
        {columns.map(({ key, header, align, total }, index) => (
          <td
            key={key}
            role="cell"
            className={cn(
              "px-4 py-3 max-md:p-0",
              align === "end" && "figures md:text-end",
              index > 0 &&
                (total === undefined
                  ? "max-md:hidden"
                  : "max-md:flex max-md:justify-between max-md:gap-3")
            )}
          >
            {index > 0 && total !== undefined && (
              <span
                aria-hidden
                className="text-xs font-normal text-muted md:hidden"
              >
                {header}
              </span>
            )}
            {index === 0 ? (total ?? "Total") : total}
          </td>
        ))}
        {actions && <td role="cell" className="max-md:hidden" />}
      </tr>
    </tfoot>
  );
}

function SelectBox({
  label,
  checked,
  partly = false,
  onChange,
}: {
  label: string;
  checked: boolean;
  partly?: boolean;
  onChange: () => void;
}) {
  return (
    <input
      type="checkbox"
      aria-label={label}
      checked={checked}
      ref={(box) => {
        if (box) box.indeterminate = partly;
      }}
      onChange={onChange}
      className="block size-4 cursor-pointer accent-accent"
    />
  );
}

interface EmptyList {
  title: string;
  message?: string;
  action?: ReactNode;
}

/**
 * The loading, empty and failed states of a `useList`, for what shows its
 * rows some other way than as a table.
 */
export function ListStates<T>({
  list,
  empty,
  children,
}: {
  list: List<T>;
  /** Shown when there is nothing yet. A search without results says so itself. */
  empty: EmptyList;
  children: (rows: readonly T[]) => ReactNode;
}) {
  const { items, loading, error, reload, narrowed } = list;
  if (items.length > 0 && !error) return children(items);
  return (
    <div className="rounded-card bg-surface shadow-card">
      {error ? (
        <ErrorState message={errorMessage(error)} onRetry={reload} />
      ) : loading ? (
        <LoadingState />
      ) : narrowed ? (
        <EmptyState
          title="Nothing found"
          message="Nothing matches this search and these filters."
        />
      ) : (
        <EmptyState {...empty} />
      )}
    </div>
  );
}

/** A DataTable for `useList`, with its loading, empty and failed states. */
export function ListTable<T>({
  list,
  empty,
  ...table
}: Omit<DataTableProps<T>, "rows" | "refreshing"> & {
  list: List<T>;
  empty: EmptyList;
}) {
  return (
    <ListStates list={list} empty={empty}>
      {(rows) => (
        <DataTable {...table} rows={rows} refreshing={list.refreshing} />
      )}
    </ListStates>
  );
}
