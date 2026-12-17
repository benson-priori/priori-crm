import { StatusBadge } from "@/components/ui/Badge";
import { ListTable } from "@/components/ui/DataTable";
import { AmountText, DateText } from "@/components/ui/Figures";
import { ListToolbar } from "@/components/ui/ListFilters";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { usePageLink } from "@/hooks/usePageLink";
import type { Query } from "@/lib/query";
import { SECTIONS } from "@/lib/sections";
import type { StatusOf } from "@/lib/statuses";
import type { OrderEntry, PurchasesReport } from "@/services/reports";

/** The orders placed in the period, with what is billed on each so far. */
export function OrderCommitments({
  query,
  metrics,
}: {
  query: Query;
  metrics: PurchasesReport["metrics"];
}) {
  const link = usePageLink();
  const list = useList<OrderEntry>("reports/purchases/orders", { fixed: query });
  const total = (amount: string) =>
    list.narrowed ? {} : { total: <AmountText amount={amount} /> };
  return (
    <>
      <ListToolbar list={list} searchLabel="Search purchase orders" />
      <ListTable
        label="Purchase orders"
        list={list}
        rowKey={({ id }) => id}
        {...(link(SECTIONS.purchaseOrders) && {
          rowLink: ({ id }: OrderEntry) =>
            `${SECTIONS.purchaseOrders.path}/${id}`,
        })}
        columns={[
          {
            key: "reference",
            header: "Order",
            cell: ({ reference }) => (
              <span className="whitespace-nowrap">{reference}</span>
            ),
          },
          {
            key: "date",
            header: "Date",
            cell: ({ date }) => <DateText value={date} />,
          },
          {
            key: "vendor",
            header: "Vendor",
            cell: ({ vendor_name }) => (
              <span className="min-w-0 break-words">{vendor_name}</span>
            ),
          },
          {
            key: "ordered",
            header: "Ordered",
            align: "end",
            cell: ({ ordered }) => <AmountText amount={ordered} />,
            ...total(metrics.po_ordered),
          },
          {
            key: "billed",
            header: "Billed",
            align: "end",
            cell: ({ billed }) => <AmountText amount={billed} />,
            ...total(metrics.po_billed),
          },
          {
            key: "open",
            header: "Not yet billed",
            align: "end",
            cell: ({ not_yet_billed }) => <AmountText amount={not_yet_billed} />,
            ...total(metrics.po_not_yet_billed),
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status }) => (
              <StatusBadge
                kind="purchaseOrder"
                status={status as StatusOf<"purchaseOrder">}
              />
            ),
          },
        ]}
        empty={{ title: "No purchase orders in this period" }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} stay />
    </>
  );
}
