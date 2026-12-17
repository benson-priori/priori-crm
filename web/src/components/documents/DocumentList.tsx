import { Download } from "lucide-react";
import type { ReactNode } from "react";

import { BulkBar } from "@/components/ui/BulkBar";
import { Button } from "@/components/ui/Button";
import { ListTable, type Column } from "@/components/ui/DataTable";
import {
  CurrencyFilter,
  DateFilter,
  ListToolbar,
  type FilterTab,
} from "@/components/ui/ListFilters";
import { Pagination } from "@/components/ui/Pagination";
import { useAction } from "@/hooks/useAction";
import type { List } from "@/hooks/useList";
import { useSelection } from "@/hooks/useSelection";
import { DOCUMENT_FILTERS } from "@/lib/filters";
import { downloadExcel, type DocumentPath } from "@/services/documents";

/**
 * A list of quotes, invoices, orders or expenses: status tabs, filters, rows to tick
 * for doing one thing to several, and an export of what is shown.
 */
export function DocumentList<T extends { id: string }>({
  path,
  noun,
  list,
  tabs,
  columns,
  rowName,
  actions,
  bulk,
  flagged,
  empty,
  party,
  filters = DOCUMENT_FILTERS,
  children,
}: {
  path: DocumentPath;
  /** "invoices". */
  noun: string;
  list: List<T>;
  tabs: readonly FilterTab[];
  columns: readonly Column<T>[];
  /** Its reference, such as INV-0005. */
  rowName: (row: T) => string;
  actions: (row: T) => ReactNode;
  /** Buttons for the ticked rows. `clear` unticks them when it is done. */
  bulk: (rows: T[], clear: () => void) => ReactNode;
  flagged?: (row: T) => boolean;
  empty: { title: string; message?: string; action?: ReactNode };
  /** The list is only of this customer or vendor. */
  party?: Readonly<Record<string, string>> | undefined;
  /** The query parameters the list and its export take. */
  filters?: readonly string[];
  /** More filters, before the currency and the dates. */
  children?: ReactNode;
}) {
  const { selected, clear, selection } = useSelection(
    list.items,
    ({ id }) => id
  );
  const { busy, act } = useAction();

  const exportRows = () =>
    act(
      "export",
      () =>
        downloadExcel(path, {
          ...party,
          search: list.search,
          ...Object.fromEntries(
            filters.map((name) => [name, list.filter(name)])
          ),
        }),
      ""
    );

  return (
    <>
      <ListToolbar list={list} searchLabel={`Search ${noun}`} tabs={tabs}>
        {children}
        <CurrencyFilter list={list} />
        <DateFilter list={list} />
        <Button
          icon={Download}
          className="md:ms-auto"
          pending={busy === "export"}
          disabled={list.items.length === 0}
          onClick={() => void exportRows()}
        >
          Excel
        </Button>
      </ListToolbar>
      <ListTable
        label={noun}
        list={list}
        columns={columns}
        rowKey={({ id }) => id}
        rowLink={({ id }) => `/${path}/${id}`}
        rowName={rowName}
        selection={selection}
        actions={actions}
        {...(flagged && { flagged })}
        empty={empty}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      <BulkBar count={selected.length} onClear={clear}>
        {bulk(selected, clear)}
      </BulkBar>
    </>
  );
}
