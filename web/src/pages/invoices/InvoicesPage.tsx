import { Plus } from "lucide-react";

import { InvoiceList } from "@/components/invoices/InvoiceList";
import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";

export default function InvoicesPage() {
  const add = (
    <ButtonLink to="/invoices/new" variant="primary" icon={Plus}>
      New invoice
    </ButtonLink>
  );
  return (
    <>
      <PageHeader
        title="Invoices"
        description="What you bill, and what is still to be paid"
        actions={add}
      />
      <InvoiceList action={add} />
    </>
  );
}
