import { pageAt, type Query } from "@/lib/query";
import type { Section } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

/**
 * Where a figure or a row leads, or undefined when this person may not open
 * that section. `page` is the part of the address below the section.
 */
export function usePageLink() {
  const { can } = useOrganisation();
  return (section: Section, query?: Query, page = ""): string | undefined =>
    can(section) ? pageAt(`${section.path}${page}`, query) : undefined;
}
