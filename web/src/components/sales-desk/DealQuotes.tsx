import { Plus } from "lucide-react";
import { Link } from "react-router-dom";

import { StatusBadge } from "@/components/ui/Badge";
import { ButtonLink } from "@/components/ui/Button";
import { DateText, Money } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { pageAt } from "@/lib/query";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import type { DealRow } from "@/services/deals";
import { getQuotesOfDeal } from "@/services/sales-quotes";

const PATH = SECTIONS.deskQuotes.path;

/** The quotes of a deal, and the way to write one while it is open. */
export function DealQuotes({ deal }: { deal: DealRow }) {
  const { can } = useOrganisation();
  const loaded = useResource(`sales-desk/quotes?deal=${deal.id}`, (signal) =>
    getQuotesOfDeal(deal.id, signal)
  );
  return (
    <Card
      title="Quotes"
      actions={
        deal.status === "open" &&
        can(SECTIONS.products) && (
          <ButtonLink
            size="sm"
            icon={Plus}
            to={pageAt(`${PATH}/new`, { deal: deal.id })}
          >
            New quote
          </ButtonLink>
        )
      }
    >
      <ResourceView resource={loaded}>
        {(quotes) =>
          quotes.length === 0 ? (
            <p className="text-sm text-muted">No quotes yet.</p>
          ) : (
            <ul className="-my-2 divide-y divide-line text-sm">
              {quotes.map((quote) => (
                <li
                  key={quote.id}
                  className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5"
                >
                  <span>
                    <Link
                      to={`${PATH}/${quote.id}`}
                      className="text-accent hover:underline"
                    >
                      {quote.quote_number}
                    </Link>
                    <span className="ms-2 text-xs text-muted">
                      <DateText value={quote.quote_date} />
                    </span>
                  </span>
                  <span className="flex items-center gap-3">
                    <Money amount={quote.total} currency={quote.currency} />
                    <StatusBadge kind="salesQuote" status={quote.status} />
                  </span>
                </li>
              ))}
            </ul>
          )
        }
      </ResourceView>
    </Card>
  );
}
