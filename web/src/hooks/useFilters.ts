import { useSearchParams } from "react-router-dom";

import { withFilters, type FilterChanges } from "@/lib/query";

/** What a page is narrowed by, in its address. */
export function useFilters() {
  const [params, setParams] = useSearchParams();
  return {
    filter: (name: string) => params.get(name) ?? undefined,
    /** Undefined or empty removes one. It goes back to the first page. */
    setFilters: (changes: FilterChanges) =>
      setParams((previous) => withFilters(previous, changes), {
        replace: true,
      }),
  };
}

export type Filters = ReturnType<typeof useFilters>;
