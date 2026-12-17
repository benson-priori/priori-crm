import { useParams } from "react-router-dom";

import { SalesQuoteEditor } from "@/components/sales-desk/SalesQuoteEditor";
import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import { getDeal } from "@/services/deals";
import { getSalesQuote } from "@/services/sales-quotes";

export default function EditQuotePage() {
  const { id = "" } = useParams();
  const loaded = useResource(`sales-desk/quotes/${id}/edit`, async (signal) => {
    const quote = await getSalesQuote(id, signal);
    return { quote, deal: await getDeal(quote.deal.id, signal) };
  });
  return (
    <ResourceView resource={loaded}>
      {({ quote, deal }) => (
        <>
          <PageHeader title={`Edit ${quote.quote_number}`} />
          {quote.can_edit ? (
            <SalesQuoteEditor saved={quote} deal={deal} />
          ) : (
            <div className="rounded-card bg-surface shadow-card">
              <EmptyState
                title={`${quote.quote_number} cannot be changed`}
                message="Only a draft can be changed. Duplicate it to write a new one."
                action={
                  <ButtonLink to={`${SECTIONS.deskQuotes.path}/${quote.id}`}>
                    Go back to {quote.quote_number}
                  </ButtonLink>
                }
              />
            </div>
          )}
        </>
      )}
    </ResourceView>
  );
}
