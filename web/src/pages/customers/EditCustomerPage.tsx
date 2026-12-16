import { useNavigate, useParams } from "react-router-dom";

import { CustomerEditor } from "@/components/customers/CustomerEditor";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { customerChanges, customerToForm } from "@/lib/customers/form";
import { useToast } from "@/providers/feedback-context";
import {
  customerName,
  getCustomer,
  updateCustomer,
} from "@/services/customers";
import type { Schema } from "@/lib/schema";

export default function EditCustomerPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const loaded = useResource(`customers/${id}`, (signal) =>
    getCustomer(id, signal)
  );
  return (
    <ResourceView resource={loaded}>
      {({ customer }) => {
        const opened = customerToForm(customer);
        return (
          <>
            <PageHeader title={`Edit ${customerName(customer)}`} />
            <CustomerEditor
              key={customer.id}
              opened={opened}
              saveLabel="Save changes"
              cancelTo={`/customers/${id}`}
              save={async (values, markSaved) => {
                const changes = customerChanges(opened, values);
                if (Object.keys(changes).length > 0) {
                  await updateCustomer(
                    id,
                    customer.version ?? 1,
                    changes as Schema<"CustomerUpdate">
                  );
                }
                markSaved();
                toast.success("Your changes are saved.");
                void navigate(`/customers/${id}`, { replace: true });
              }}
            />
          </>
        );
      }}
    </ResourceView>
  );
}
