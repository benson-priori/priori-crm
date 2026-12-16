import type { ReactNode } from "react";

import { Button } from "@/components/ui/Button";
import { formatNumber } from "@/lib/formats";

/** What can be done to the ticked rows. It stays in view at the bottom. */
export function BulkBar({
  count,
  onClear,
  children,
}: {
  count: number;
  onClear: () => void;
  /** Its buttons. */
  children: ReactNode;
}) {
  if (count === 0) return null;
  return (
    <div
      role="region"
      aria-label="Selected rows"
      className="sticky bottom-3 z-10 mt-3 flex flex-wrap items-center gap-2 rounded-card bg-surface px-4 py-3 shadow-float ring-1 ring-line-2"
    >
      <p role="status" className="me-auto text-sm text-head">
        {formatNumber(count)} selected
      </p>
      {children}
      <Button size="sm" variant="ghost" onClick={onClear}>
        Clear
      </Button>
    </div>
  );
}
