import { X } from "lucide-react";

import { IconButton } from "@/components/ui/Button";
import { Picker } from "@/components/ui/Combobox";
import type { List } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import { getVendor, searchAllVendors } from "@/services/vendors";

/** Narrows a list to one vendor. It needs the vendors to choose from. */
export function VendorFilter<T>({ list }: { list: List<T> }) {
  const { can } = useOrganisation();
  const allowed = can(SECTIONS.vendors);
  const id = list.filter("vendorId");
  const vendor = useResource(allowed && id ? `vendors/${id}` : null, (signal) =>
    getVendor(id ?? "", signal)
  );
  if (!allowed) return null;
  return (
    <div className="flex items-center gap-1 max-md:grow">
      <div className="w-full md:w-50">
        <Picker
          control={{ "aria-label": "Vendor", placeholder: "All vendors" }}
          selected={
            id ? { id, label: vendor.data?.vendor_name ?? "…" } : undefined
          }
          source="vendor-filter"
          load={searchAllVendors}
          none="No vendor matches."
          onSelect={(choice) => list.setFilters({ vendorId: choice.id })}
        />
      </div>
      {id && (
        <IconButton
          icon={X}
          size="sm"
          label="Show every vendor"
          onClick={() => list.setFilters({ vendorId: undefined })}
        />
      )}
    </div>
  );
}
