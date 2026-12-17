import { useResource } from "@/hooks/useResource";
import { useOrganisation } from "@/providers/organisation-context";
import { getReps } from "@/services/sales-desk";

/** The people of the Sales Desk, for filters and for who owns a record. */
export function useReps() {
  const { context } = useOrganisation();
  const reps = useResource("sales-desk/reps", getReps);
  const people = reps.data ?? [];
  return {
    loaded: reps,
    people,
    options: people.map(({ id, name }) => ({ value: id, label: name })),
    /** Who a new record belongs to at first: the person adding it. */
    mine: people.some(({ id }) => id === context.user.id)
      ? context.user.id
      : (people[0]?.id ?? ""),
  };
}
