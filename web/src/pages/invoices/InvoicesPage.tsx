import { Plus } from "lucide-react";

import { InvoiceList } from "@/components/invoices/InvoiceList";
import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

export default function InvoicesPage() {
  const { can } = useOrganisation();
  // It starts with who it is for.
  const add = can(SECTIONS.customers) && (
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
