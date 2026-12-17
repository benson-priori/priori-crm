import { Button } from "@/components/ui/Button";
import { formatNumber } from "@/lib/formats";
import type { PageMetadata } from "@/lib/schema";

/** Shows nothing when everything fits on one page. */
export function Pagination({
  metadata,
  onPage,
  stay = false,
}: {
  metadata: PageMetadata | undefined;
  onPage: (page: number) => void;
  /** Further down a page: another page of rows does not scroll to the top. */
  stay?: boolean;
}) {
  if (!metadata || (!metadata.has_prev && !metadata.has_next)) return null;
  const { page, per_page, total, has_next, has_prev } = metadata;
  const from = (page - 1) * per_page + 1;
  const to = Math.min(page * per_page, total ?? page * per_page);
  const go = (next: number) => {
    onPage(next);
    if (!stay) window.scrollTo({ top: 0 });
  };
  return (
    <nav
      aria-label="Pages"
      className="flex items-center justify-between gap-3 px-0.5 pt-3 text-xs text-muted"
    >
      <span role="status" className="figures">
        {formatNumber(from)}–{formatNumber(to)}
        {total != null && ` of ${formatNumber(total)}`}
      </span>
      <span className="flex gap-1.5">
        <Button size="sm" disabled={!has_prev} onClick={() => go(page - 1)}>
          Previous
        </Button>
        <Button size="sm" disabled={!has_next} onClick={() => go(page + 1)}>
          Next
        </Button>
      </span>
    </nav>
  );
}
