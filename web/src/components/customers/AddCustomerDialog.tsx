import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import {
  CustomerBasics,
  CustomerBilling,
} from "@/components/customers/CustomerFields";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormError } from "@/components/ui/States";
import {
  customerField,
  customerSchema,
  newCustomer,
  toNewCustomer,
} from "@/lib/customers/form";
import { submitWith } from "@/lib/forms";
import { useOrganisation } from "@/providers/organisation-context";
import { createCustomer, type Customer } from "@/services/customers";

/** Adds a customer without leaving the quote or invoice being written. */
export function AddCustomerDialog({
  onClose,
  onAdded,
}: {
  onClose: () => void;
  onAdded: (customer: Customer) => void;
}) {
  const { context } = useOrganisation();
  const form = useForm({
    resolver: zodResolver(customerSchema),
    defaultValues: newCustomer(context.currencies[0] ?? "KES"),
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => onAdded(await createCustomer(toNewCustomer(values))),
    (field) => customerField(form.getValues("customerType"))(field)
  );
  return (
    <Dialog
      title="Add customer"
      wide
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Add customer"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <CustomerBasics form={form} />
      <CustomerBilling form={form} isNew />
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
