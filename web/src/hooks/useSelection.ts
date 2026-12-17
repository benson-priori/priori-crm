import { useState } from "react";

export interface Selection {
  has: (key: string) => boolean;
  toggle: (key: string) => void;
  /** Every row on the page, or none. */
  toggleAll: () => void;
  all: boolean;
  some: boolean;
}

/**
 * The rows of a list that are ticked. Only rows on screen count, so nothing
 * is ever done to a row of another page that can no longer be seen.
 */
export function useSelection<T>(
  rows: readonly T[],
  rowKey: (row: T) => string
): { selected: T[]; clear: () => void; selection: Selection } {
  const [keys, setKeys] = useState<ReadonlySet<string>>(new Set());
  const selected = rows.filter((row) => keys.has(rowKey(row)));
  const all = rows.length > 0 && selected.length === rows.length;
  return {
    selected,
    clear: () => setKeys(new Set()),
    selection: {
      has: (key) => keys.has(key),
      toggle: (key) =>
        setKeys((previous) => {
          const next = new Set(previous);
          if (!next.delete(key)) next.add(key);
          return next;
        }),
      toggleAll: () => setKeys(new Set(all ? [] : rows.map(rowKey))),
      all,
      some: selected.length > 0 && !all,
    },
  };
}
