import { useState, type ReactNode } from "react";

import { Picker } from "@/components/ui/Combobox";
import { Field } from "@/components/ui/Field";
import { Money } from "@/components/ui/Figures";
import { AddVendorDialog } from "@/components/vendors/AddVendorDialog";
import { useAction } from "@/hooks/useAction";
import { amountsOf } from "@/lib/documents/totals";
import { SECTIONS } from "@/lib/sections";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { getVendor, searchVendors, type Vendor } from "@/services/vendors";

/**
 * The field that chooses who an order or an expense is from, and a way to
 * add someone new. `dialog` goes outside the form the field is in.
 */
export function useVendorField({
  opened,
  onChoose,
}: {
  opened: Vendor | undefined;
  onChoose: (vendor: Vendor) => void;
}): {
  vendor: Vendor | undefined;
  field: (error: string | undefined) => ReactNode;
  dialog: ReactNode;
} {
  const { can } = useOrganisation();
  const toast = useToast();
  const { act } = useAction();
  const [vendor, setVendor] = useState(opened);
  const [adding, setAdding] = useState(false);

  const choose = (next: Vendor) => {
    setVendor(next);
    onChoose(next);
  };
  const pick = async (id: string) => {
    const found = await act(id, () => getVendor(id), "");
    if (found) choose(found.answer);
  };
  const owed = amountsOf(vendor?.balances ?? [], "unpaid");

  return {
    vendor,
    field: (error) => (
      <Field
        label="Vendor"
        required
        error={error}
        hint={
          vendor && (
            <>
              {vendor.currency}
              {owed.map(({ currency, amount }) => (
                <span key={currency}>
                  {" · "}You owe <Money amount={amount} currency={currency} />
                </span>
              ))}
            </>
          )
        }
      >
        {(control) => (
          <Picker
            control={{ ...control, placeholder: "Search by name or code" }}
            selected={vendor && { id: vendor.id, label: vendor.vendor_name }}
            source="vendors"
            load={searchVendors}
            none="No active vendor matches."
            extra={
              can(SECTIONS.vendors)
                ? { label: "Add a vendor", onSelect: () => setAdding(true) }
                : undefined
            }
            onSelect={({ id }) => void pick(id)}
          />
        )}
      </Field>
    ),
    dialog: adding && (
      <AddVendorDialog
        onClose={() => setAdding(false)}
        onAdded={(added) => {
          setAdding(false);
          toast.success(`${added.vendor_name} is added.`);
          choose(added);
        }}
      />
    ),
  };
}
