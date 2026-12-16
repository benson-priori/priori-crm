import { useNavigate } from "react-router-dom";

import { CustomerEditor } from "@/components/customers/CustomerEditor";
import { PageHeader } from "@/components/ui/Page";
import { newCustomer, toNewCustomer } from "@/lib/customers/form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { createCustomer, customerName } from "@/services/customers";

export default function NewCustomerPage() {
  const { context } = useOrganisation();
  const navigate = useNavigate();
  const toast = useToast();
  return (
    <>
      <PageHeader title="Add customer" />
      <CustomerEditor
        opened={newCustomer(context.currencies[0] ?? "KES")}
        isNew
        saveLabel="Add customer"
        cancelTo="/customers"
        save={async (values, markSaved) => {
          const added = await createCustomer(toNewCustomer(values));
          markSaved();
          toast.success(`${customerName(added)} is added.`);
          void navigate(`/customers/${added.id}`, { replace: true });
        }}
      />
    </>
  );
}
