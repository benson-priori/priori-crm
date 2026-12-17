import type { Option } from "../settings/options.ts";

/** Who can own it. Who does now stays a choice after leaving the team. */
export const withOwner = (
  people: readonly Option[],
  owner: { id: string; name: string } | null | undefined
): readonly Option[] =>
  !owner || people.some(({ value }) => value === owner.id)
    ? people
    : [{ value: owner.id, label: owner.name }, ...people];
