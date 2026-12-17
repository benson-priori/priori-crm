import { useState } from "react";

import { Picker, type Choice } from "@/components/ui/Combobox";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { useAction } from "@/hooks/useAction";
import { linkCustomer, type CompanyDetail } from "@/services/companies";
import { searchCustomers } from "@/services/customers";

/** Says which customer of accounting a company is. */
export function LinkCustomerDialog({
  company,
  onClose,
  onLinked,
}: {
  company: CompanyDetail;
  onClose: () => void;
  onLinked: () => void;
}) {
  const { busy, act } = useAction();
  const [chosen, setChosen] = useState<Choice>();
  const [missing, setMissing] = useState(false);

  const link = async () => {
    if (!chosen) {
      setMissing(true);
      return;
    }
    const done = await act(
      company.id,
      () => linkCustomer(company.id, chosen.id),
      `${company.name} is linked to ${chosen.label}.`
    );
    if (done) onLinked();
  };

  return (
    <Dialog
      title={company.customer ? "Change the customer" : "Link to a customer"}
      onClose={onClose}
      busy={Boolean(busy)}
      footer={
        <DialogActions
          confirmLabel="Link"
          onCancel={onClose}
          onConfirm={() => void link()}
          pending={Boolean(busy)}
        />
      }
    >
      <p className="text-sm text-muted">
        Quotes of {company.name} are billed to this customer in Business
        Central.
      </p>
      <Field
        label="Customer"
        required
        error={missing && !chosen ? "Choose a customer." : undefined}
      >
        {(control) => (
          <Picker
            control={{ ...control, placeholder: "Search by name or code" }}
            selected={chosen}
            source="customers"
            load={searchCustomers}
            none="No active customer matches."
            onSelect={setChosen}
          />
        )}
      </Field>
    </Dialog>
  );
}
