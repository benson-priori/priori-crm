import { X } from "lucide-react";

import { IconButton } from "@/components/ui/Button";
import { Picker } from "@/components/ui/Combobox";
import type { List } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import {
  customerName,
  getCustomer,
  searchAllCustomers,
} from "@/services/customers";
import { getVendor, searchAllVendors } from "@/services/vendors";

const PARTIES = {
  customer: {
    filter: "customerId",
    label: "Customer",
    section: SECTIONS.customers,
    search: searchAllCustomers,
    name: async (id: string, signal: AbortSignal) =>
      customerName((await getCustomer(id, signal)).customer),
  },
  vendor: {
    filter: "vendorId",
    label: "Vendor",
    section: SECTIONS.vendors,
    search: searchAllVendors,
    name: async (id: string, signal: AbortSignal) =>
      (await getVendor(id, signal)).vendor_name,
  },
} as const;

/**
 * Narrows a list or a report to one customer or vendor. It needs their
 * section, to choose from.
 */
export function PartyFilter({
  party,
  list,
}: {
  party: keyof typeof PARTIES;
  list: Pick<List<unknown>, "filter" | "setFilters">;
}) {
  const { can } = useOrganisation();
  const { filter, label, section, search, name } = PARTIES[party];
  const allowed = can(section);
  const id = list.filter(filter);
  const chosen = useResource(
    allowed && id ? `${party}-name/${id}` : null,
    (signal) => name(id ?? "", signal)
  );
  if (!allowed) return null;
  return (
    <div className="flex items-center gap-1 max-md:grow">
      <div className="w-full md:w-50">
        <Picker
          control={{ "aria-label": label, placeholder: `All ${party}s` }}
          selected={id ? { id, label: chosen.data ?? "…" } : undefined}
          source={`${party}-filter`}
          load={search}
          none={`No ${party} matches.`}
          onSelect={(choice) => list.setFilters({ [filter]: choice.id })}
        />
      </div>
      {id && (
        <IconButton
          icon={X}
          size="sm"
          label={`Show every ${party}`}
          onClick={() => list.setFilters({ [filter]: undefined })}
        />
      )}
    </div>
  );
}
