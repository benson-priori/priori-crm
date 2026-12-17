import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useKept } from "@/hooks/useKept";
import { useResource } from "@/hooks/useResource";
import { apiGet, type Query } from "@/lib/api";
import { withFilters, type FilterChanges } from "@/lib/query";
import type { PageMetadata } from "@/lib/schema";
import { useOrganisation } from "@/providers/organisation-context";

interface Page<T> {
  items: T[];
  metadata: PageMetadata;
}

const SEARCH_DELAY_MS = 300;

/**
 * One page of a list from the API.
 *
 * The page, the search and the filters are in the address, so Back, a
 * reload and a link from the dashboard all show the same rows. `filters`
 * names the query parameters the list takes; `fixed` adds ones the address
 * must not change, such as the customer of a customer's invoices.
 */
export function useList<T>(
  path: string,
  options: { filters?: readonly string[]; fixed?: Query } = {}
) {
  const { context } = useOrganisation();
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Math.trunc(Number(params.get("page"))) || 1);
  const search = params.get("search") ?? "";

  /** What the list is narrowed by, as the API takes it. */
  const narrowing = (except: readonly string[] = []): Query => ({
    ...Object.fromEntries(
      (options.filters ?? [])
        .filter((name) => !except.includes(name))
        .map((name) => [name, params.getAll(name)])
    ),
    search,
    ...options.fixed,
  });

  const query: Query = {
    ...narrowing(),
    page,
    per_page: context.preferences.rowsPerPage,
    withTotal: true,
  };

  const resource = useResource<Page<T>>(
    `${path}?${JSON.stringify(query)}`,
    (signal) => apiGet(path, query, signal)
  );

  // While another page loads the last one stays on screen, dimmed by the
  // table. Another path would be another list.
  const visible = useKept(resource.data, path);

  /** Change filters (undefined removes one) and go back to the first page. */
  const setFilters = (changes: FilterChanges) =>
    setParams((previous) => withFilters(previous, changes), { replace: true });

  const setPage = (next: number) =>
    setParams((previous) => {
      const changed = new URLSearchParams(previous);
      if (next > 1) changed.set("page", String(next));
      else changed.delete("page");
      return changed;
    });

  // What is typed shows at once; the address and the request follow.
  const [typed, setTyped] = useState(search);
  const [applied, setApplied] = useState(search);
  if (applied !== search) {
    // The address changed: by the timer below, or some other way such as Back.
    if (typed.trim() !== search) setTyped(search);
    setApplied(search);
  }
  useEffect(() => {
    if (typed.trim() === search) return;
    const timer = setTimeout(
      () => setFilters({ search: typed.trim() }),
      SEARCH_DELAY_MS
    );
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- setFilters is new on every render
  }, [typed, search]);

  return {
    items: visible?.items ?? [],
    metadata: visible?.metadata,
    page,
    setPage,
    search: typed,
    setSearch: setTyped,
    filter: (name: string) => params.get(name) ?? undefined,
    filterValues: (name: string) => params.getAll(name),
    setFilters,
    /**
     * The search and the filters but those named, for what goes with the
     * list: its export, its figures, and the counts of its tabs.
     */
    narrowing,
    /** A search or filter narrows the list, so "nothing found" is not "none yet". */
    narrowed:
      search !== "" || (options.filters ?? []).some((name) => params.has(name)),
    loading: resource.loading && !visible,
    refreshing: resource.refreshing || (resource.loading && Boolean(visible)),
    error: resource.error,
    reload: resource.reload,
  };
}

export type List<T> = ReturnType<typeof useList<T>>;
