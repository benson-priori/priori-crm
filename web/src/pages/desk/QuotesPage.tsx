import { Plus } from "lucide-react";
import { Navigate } from "react-router-dom";

import { PartyFilter } from "@/components/documents/PartyFilter";
import { OwnerFilter } from "@/components/sales-desk/OwnerFilter";
import { SalesQuoteTable } from "@/components/sales-desk/SalesQuoteTable";
import { ButtonLink } from "@/components/ui/Button";
import { CurrencyFilter, ListToolbar } from "@/components/ui/ListFilters";
import { NarrowedChips } from "@/components/ui/NarrowedChips";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { ADD, useOpenParam } from "@/hooks/useOpenParam";
import { useResource } from "@/hooks/useResource";
import { useSalesQuoteActions } from "@/hooks/useSalesQuoteActions";
import { SECTIONS } from "@/lib/sections";
import { STATUSES } from "@/lib/statuses";
import { getProduct } from "@/services/products";
import { useOrganisation } from "@/providers/organisation-context";
import {
  getSalesQuoteCounts,
  SALES_QUOTES,
  type SalesQuoteRow,
} from "@/services/sales-quotes";

const NEW = `${SECTIONS.deskQuotes.path}/new`;
const TABS = [
  "draft",
  "sent",
  "accepted",
  "synced",
  "declined",
  "expired",
] as const;

export default function QuotesPage() {
  const { can } = useOrganisation();
  const list = useList<SalesQuoteRow>(SALES_QUOTES, {
    filters: ["status", "ownerId", "companyId", "productId", "currency"],
  });
  const narrowing = list.narrowing(["status"]);
  const counts = useResource(
    `${SALES_QUOTES}/counts?${JSON.stringify(narrowing)}`,
    (signal) => getSalesQuoteCounts(narrowing, signal)
  );
  const productId = list.filter("productId");
  const product = useResource(
    productId ? `products/${productId}` : null,
    (signal) => getProduct(productId ?? "", signal)
  );
  const { items, dialogs } = useSalesQuoteActions({
    onChanged: () => {
      list.reload();
      counts.reload();
    },
  });
  const adding = useOpenParam(ADD);
  if (adding.value) return <Navigate to={NEW} replace />;

  const add = can(SECTIONS.products) && (
    <ButtonLink variant="primary" icon={Plus} to={NEW}>
      New quote
    </ButtonLink>
  );
  return (
    <>
      <PageHeader
        title="Quotes"
        description="Prices offered on your deals, before tax"
        actions={add}
      />
      <ListToolbar
        list={list}
        searchLabel="Search quotes"
        tabs={[
          { value: "", label: "All", count: counts.data?.all },
          ...TABS.map((value) => ({
            value,
            label: STATUSES.salesQuote[value].label,
            count: counts.data?.[value],
          })),
        ]}
      >
        <OwnerFilter list={list} />
        <CurrencyFilter list={list} />
        <PartyFilter party="company" list={list} />
      </ListToolbar>
      <NarrowedChips
        onClear={list.setFilters}
        chips={[
          productId && {
            text: `With ${product.data?.name ?? "one product"}`,
            clear: { productId: undefined },
          },
        ]}
      />
      <SalesQuoteTable
        list={list}
        items={items}
        empty={{
          title: "No quotes yet",
          message: "Choose a deal and its products. The prices come from the catalogue.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {dialogs}
    </>
  );
}
