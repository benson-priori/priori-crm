import { useState, type ReactNode } from "react";

import { CompanyDialog } from "@/components/sales-desk/CompanyDialog";
import { Picker, type Choice } from "@/components/ui/Combobox";
import { Field } from "@/components/ui/Field";
import { searchCompanies, type Company } from "@/services/companies";

/**
 * The field that chooses the company of a deal or a planned deal, and a way
 * to add one. `dialog` goes outside the form the field is in.
 */
export function useCompanyField({
  opened,
  locked,
  onChoose,
}: {
  opened: Choice | undefined;
  /** Why it cannot be changed now, if it cannot. */
  locked?: string | undefined;
  onChoose: (company: Company) => void;
}): {
  field: (error: string | undefined) => ReactNode;
  dialog: ReactNode;
} {
  const [chosen, setChosen] = useState(opened);
  const [adding, setAdding] = useState(false);
  const choose = (company: Company) => {
    setChosen({ id: company.id, label: company.name });
    onChoose(company);
  };
  return {
    field: (error) => (
      <Field label="Company" required error={error} hint={locked}>
        {(control) => (
          <Picker
            control={{
              ...control,
              disabled: Boolean(locked),
              placeholder: "Search by name",
            }}
            selected={chosen}
            source="companies"
            load={searchCompanies}
            none="No company matches."
            extra={{ label: "Add a company", onSelect: () => setAdding(true) }}
            onSelect={({ company }) => choose(company)}
          />
        )}
      </Field>
    ),
    dialog: adding && (
      <CompanyDialog
        onClose={() => setAdding(false)}
        onSaved={(company) => {
          setAdding(false);
          choose(company);
        }}
      />
    ),
  };
}
