import { Link } from "react-router-dom";

import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import { getQuotesOfDeal } from "@/services/sales-quotes";

/** The Sales Desk quote that this one was made from. */
export function SalesDeskQuote({
  quoteId,
  dealId,
}: {
  quoteId: string;
  dealId: string;
}) {
  const loaded = useResource(`sales-desk/quotes?deal=${dealId}`, (signal) =>
    getQuotesOfDeal(dealId, signal)
  );
  const from = loaded.data?.find(
    ({ synced_quote }) => synced_quote?.id === quoteId
  );
  if (!from) return "—";
  return (
    <Link
      to={`${SECTIONS.deskQuotes.path}/${from.id}`}
      className="text-accent hover:underline"
    >
      {from.quote_number}
    </Link>
  );
}
