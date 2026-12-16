import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import {
  CustomerAddress,
  CustomerBasics,
  CustomerBilling,
  CustomerBusiness,
} from "@/components/customers/CustomerFields";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Card } from "@/components/ui/Page";
import { FormError } from "@/components/ui/States";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import {
  customerField,
  customerSchema,
  type CustomerForm,
  type CustomerValues,
} from "@/lib/customers/form";
import { submitWith } from "@/lib/forms";

/** The whole customer form, for adding and for editing one. */
export function CustomerEditor({
  opened,
  isNew = false,
  saveLabel,
  cancelTo,
  save,
}: {
  opened: CustomerForm;
  isNew?: boolean;
  saveLabel: string;
  cancelTo: string;
  /** `markSaved` before leaving the page, so it does not ask about changes. */
  save: (values: CustomerValues, markSaved: () => void) => Promise<void>;
}) {
  const form = useForm({
    resolver: zodResolver(customerSchema),
    defaultValues: opened,
  });
  const { errors, isDirty, isSubmitting } = form.formState;
  const markSaved = useUnsavedChanges(isDirty);
  const submit = submitWith(
    form,
    (values) => save(values, markSaved),
    (field) => customerField(form.getValues("customerType"))(field)
  );
  return (
    <form
      noValidate
      onSubmit={(event) => void submit(event)}
      className="flex max-w-215 flex-col gap-4"
    >
      <Card title="Contact">
        <CustomerBasics form={form} />
      </Card>
      <Card title="Billing">
        <CustomerBilling form={form} isNew={isNew} />
      </Card>
      <Card title="About them">
        <CustomerBusiness form={form} />
      </Card>
      <Card title="Address" description="Printed on their quotes and invoices.">
        <CustomerAddress form={form} />
      </Card>
      <FormError message={errors.root?.message} />
      <div className="flex flex-wrap justify-end gap-2 max-sm:*:grow">
        <ButtonLink to={cancelTo}>Cancel</ButtonLink>
        <Button type="submit" variant="primary" pending={isSubmitting}>
          {saveLabel}
        </Button>
      </div>
    </form>
  );
}
