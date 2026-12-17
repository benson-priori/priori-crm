import { FilterSelect } from "@/components/ui/ListFilters";
import type { List } from "@/hooks/useList";
import { useReps } from "@/hooks/useReps";

/** Narrows a list to what one person looks after. */
export function OwnerFilter<T>({ list }: { list: List<T> }) {
  const { options } = useReps();
  if (options.length < 2) return null;
  return (
    <FilterSelect
      list={list}
      name="ownerId"
      label="Owner"
      all="Everyone"
      options={options}
    />
  );
}
