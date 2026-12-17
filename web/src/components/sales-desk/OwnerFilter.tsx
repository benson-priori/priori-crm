import { FilterSelect } from "@/components/ui/ListFilters";
import type { Filters } from "@/hooks/useFilters";
import { useReps } from "@/hooks/useReps";

/** Narrows a list to what one person looks after. */
export function OwnerFilter({ list }: { list: Filters }) {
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
