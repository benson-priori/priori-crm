import { NarrowedChips } from "@/components/ui/NarrowedChips";
import type { List } from "@/hooks/useList";
import { DUE_FILTERS } from "@/lib/filters";
import { formatDate } from "@/lib/formats";
import { statusLook, type StatusKind } from "@/lib/statuses";

const listed = new Intl.ListFormat("en", { type: "disjunction" });

/**
 * Several statuses, and the due date. A figure on the dashboard or in a
 * report opens a list this way.
 */
export function NarrowedBy<T>({
  list,
  kind,
}: {
  list: List<T>;
  kind: StatusKind;
}) {
  const statuses = list.filterValues("statuses");
  const [from, to] = DUE_FILTERS.map((name) => list.filter(name));
  const due =
    from && to
      ? `Due ${formatDate(from)} to ${formatDate(to)}`
      : from
        ? `Due from ${formatDate(from)}`
        : to && `Due by ${formatDate(to)}`;
  return (
    <NarrowedChips
      onClear={list.setFilters}
      chips={[
        statuses.length > 0 && {
          text: listed.format(
            statuses.map((status) => statusLook(kind, status).label)
          ),
          clear: { statuses: undefined },
        },
        due && {
          text: due,
          clear: { dueDateFrom: undefined, dueDateTo: undefined },
        },
      ]}
    />
  );
}
