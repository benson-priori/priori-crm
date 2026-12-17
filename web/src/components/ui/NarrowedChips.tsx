import { X } from "lucide-react";

import type { FilterChanges } from "@/lib/query";

export interface Narrowing {
  text: string;
  /** What to change to take it off again. */
  clear: FilterChanges;
}

/** What a list is narrowed by that has no field of its own. */
export function NarrowedChips({
  chips,
  onClear,
}: {
  chips: readonly (Narrowing | false | "" | undefined)[];
  onClear: (changes: FilterChanges) => void;
}) {
  const shown = chips.filter((chip) => typeof chip === "object");
  if (shown.length === 0) return null;
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-muted">
      Showing only
      {shown.map(({ text, clear }) => (
        <button
          key={text}
          type="button"
          onClick={() => onClear(clear)}
          className="inline-flex items-center gap-1.5 rounded-full bg-accent-50 px-2.5 py-1 text-start font-medium text-accent hover:bg-accent-100"
        >
          {text}
          <X size={12} aria-hidden />
          <span className="sr-only">(show all)</span>
        </button>
      ))}
    </div>
  );
}
