import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select } from "@/components/ui/Inputs";
import { FormError, ResourceView } from "@/components/ui/States";
import { useReps } from "@/hooks/useReps";
import { INDUSTRIES } from "@/lib/customers/form";
import { camelPath, submitWith } from "@/lib/forms";
import {
  companySchema,
  companyToForm,
  newCompany,
} from "@/lib/sales-desk/company-form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  createCompany,
  updateCompany,
  type Company,
  type CompanyDetail,
} from "@/services/companies";

interface Props {
  /** The company to change. A new one when left out. */
  company?: CompanyDetail | undefined;
  onClose: () => void;
  onSaved: (company: Company) => void;
}

/** Adds a company to the Sales Desk, or changes its details. */
export function CompanyDialog(props: Props) {
  const reps = useReps();
  if (reps.loaded.data) return <CompanyForm {...props} reps={reps} />;
  return (
    <Dialog title="Company" wide onClose={props.onClose}>
      <ResourceView resource={reps.loaded}>{() => null}</ResourceView>
    </Dialog>
  );
}

function CompanyForm({
  company,
  onClose,
  onSaved,
  reps,
}: Props & { reps: ReturnType<typeof useReps> }) {
  const { context } = useOrganisation();
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(companySchema),
    defaultValues: company
      ? companyToForm(company)
      : newCompany(context.reportingCurrency, reps.mine),
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async ({ currency, ...values }) => {
      const saved = company
        ? await updateCompany(company, {
            ...values,
            // A locked one is refused, also when it is the same.
            ...(!company.currency_locked && { currency }),
          })
        : await createCompany({ ...values, currency });
      toast.success(
        company ? "Your changes are saved." : `${saved.name} is added.`
      );
      onSaved(saved);
    },
    camelPath
  );
  const currencies = [
    ...new Set([...context.currencies, ...(company ? [company.currency] : [])]),
  ];
  const label = company ? "Save changes" : "Add company";

  return (
    <Dialog
      title={company ? `Edit ${company.name}` : "Add company"}
      wide
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel={label}
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <FormField form={form} name="name" label="Company name" required>
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FieldGrid>
        <FormField form={form} name="contact" label="Main contact">
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="email" label="Email">
          {(control) => (
            <Input {...control} type="email" autoComplete="off" />
          )}
        </FormField>
        <FormField form={form} name="phone" label="Phone">
          {(control) => <Input {...control} type="tel" autoComplete="off" />}
        </FormField>
        <FormField form={form} name="city" label="City">
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="industry" label="Industry">
          {(control) => (
            <Select {...control}>
              <option value="">Not set</option>
              {/* One typed before the list was fixed stays. */}
              <Options
                options={[
                  ...new Set([
                    ...INDUSTRIES,
                    ...(company?.industry ? [company.industry] : []),
                  ]),
                ].map((value) => ({ value, label: value }))}
              />
            </Select>
          )}
        </FormField>
        <FormField form={form} name="tenantDomain" label="Microsoft 365 tenant">
          {(control) => (
            <Input
              {...control}
              autoComplete="off"
              placeholder="contoso.onmicrosoft.com"
            />
          )}
        </FormField>
        <FormField
          form={form}
          name="currency"
          label="Currency"
          required
          hint={
            company?.currency_locked && "Fixed, because the company has deals."
          }
        >
          {(control) => (
            <Select {...control} disabled={company?.currency_locked}>
              <Options
                options={currencies.map((value) => ({ value, label: value }))}
              />
            </Select>
          )}
        </FormField>
        <FormField form={form} name="ownerId" label="Owner">
          {(control) => (
            <Select {...control}>
              <option value="">Nobody</option>
              <Options options={reps.options} />
            </Select>
          )}
        </FormField>
      </FieldGrid>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
