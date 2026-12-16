import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useResource } from "@/hooks/useResource";
import { apiGet, type Query } from "@/lib/api";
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

  const query: Query = {
    ...Object.fromEntries(
      (options.filters ?? []).map((name) => [name, params.getAll(name)])
    ),
    page,
    per_page: context.preferences.rowsPerPage,
    search,
    withTotal: true,
    ...options.fixed,
  };

  const resource = useResource<Page<T>>(
    `${path}?${JSON.stringify(query)}`,
    (signal) => apiGet(path, query, signal)
  );

  // While another page loads the last one stays on screen, dimmed by the
  // table. Never across paths: that would be another list.
  const [shown, setShown] = useState<{ path: string; page: Page<T> }>();
  if (resource.data && shown?.page !== resource.data) {
    setShown({ path, page: resource.data });
  }
  const visible =
    resource.data ?? (shown?.path === path ? shown.page : undefined);

  /** Change filters (undefined removes one) and go back to the first page. */
  const setFilters = (
    changes: Record<string, string | readonly string[] | undefined>
  ) =>
    setParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        next.delete("page");
        for (const [name, value] of Object.entries(changes)) {
          next.delete(name);
          const values = typeof value === "string" ? [value] : (value ?? []);
          for (const item of values) if (item) next.append(name, item);
        }
        return next;
      },
      { replace: true }
    );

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
