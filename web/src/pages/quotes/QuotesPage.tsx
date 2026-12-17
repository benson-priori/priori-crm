import { Plus } from "lucide-react";

import { QuoteList } from "@/components/quotes/QuoteList";
import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

export default function QuotesPage() {
  const { can } = useOrganisation();
  // It starts with who it is for.
  const add = can(SECTIONS.customers) && (
    <ButtonLink to="/quotes/new" variant="primary" icon={Plus}>
      New quote
    </ButtonLink>
  );
  return (
    <>
      <PageHeader
        title="Quotes"
        description="What you offer, until it is accepted and invoiced"
        actions={add}
      />
      <QuoteList action={add} />
    </>
  );
}
