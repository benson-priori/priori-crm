import { Download } from "lucide-react";
import type { ReactNode } from "react";

import { DocumentList } from "@/components/documents/DocumentList";
import { DeliveryText } from "@/components/purchase-orders/DeliveryText";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { DateText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { VendorFilter } from "@/components/vendors/VendorFilter";
import { useList } from "@/hooks/useList";
import { usePurchaseOrderActions } from "@/hooks/usePurchaseOrderActions";
import { useResource } from "@/hooks/useResource";
import { amountsOf, countOf } from "@/lib/documents/totals";
import { DOCUMENT_FILTERS } from "@/lib/filters";
import { plural } from "@/lib/formats";
import { receivedText } from "@/lib/purchase-orders/quantities";
import type { StatusOf } from "@/lib/statuses";
import {
  getPurchaseOrderCounts,
  getPurchaseOrderTotals,
  type PurchaseOrderCounts,
  type PurchaseOrderRow,
  type PurchaseOrderTotals,
} from "@/services/purchase-orders";

const FILTERS = [...DOCUMENT_FILTERS, "vendorId"];

const awaited = (status: string) =>
  ["approved", "sent", "partial"].includes(status);

/** Every purchase order, or only those of one vendor. */
export function PurchaseOrderList({
  vendorId,
  action,
}: {
  vendorId?: string | undefined;
  /** Shown when there are none yet. */
  action?: ReactNode;
}) {
  const party = vendorId ? { vendorId } : undefined;
  const list = useList<PurchaseOrderRow>("purchase-orders", {
    filters: FILTERS,
    ...(party && { fixed: party }),
  });
  // The tabs and the figures are of the same orders as the other filters.
  const query = {
    ...Object.fromEntries(
      FILTERS.filter((name) => name !== "status").map((name) => [
        name,
        list.filter(name),
      ])
    ),
    ...party,
  };
  const key = JSON.stringify(query);
  const counts = useResource(`purchase-order-counts?${key}`, (signal) =>
    getPurchaseOrderCounts(query, signal)
  );
  const totals = useResource(
    vendorId ? null : `purchase-order-totals?${key}`,
    (signal) => getPurchaseOrderTotals(query, signal)
  );
  const { busy, items, dialogs, actOnAll, pdf } = usePurchaseOrderActions({
    onChanged: () => {
      list.reload();
      counts.reload();
      totals.reload();
    },
  });

  const count = counts.data;
  const tab = (value: keyof PurchaseOrderCounts, label: string) => ({
    value: value === "all" ? "" : value,
    label,
    count: count?.[value],
  });

  return (
    <>
      {totals.data && totals.data.length > 0 && (
        <OnOrder totals={totals.data} />
      )}
      <DocumentList
        path="purchase-orders"
        noun="purchase orders"
        list={list}
        party={party}
        filters={FILTERS}
        tabs={[
          tab("all", "All"),
          tab("draft", "Draft"),
          tab("pending", "Pending approval"),
          tab("approved", "Approved"),
          tab("sent", "Sent"),
          tab("partial", "Partially received"),
          tab("received", "Received"),
          ...(count?.canceled || list.filter("status") === "canceled"
            ? [tab("canceled", "Cancelled")]
            : []),
        ]}
        columns={[
          {
            key: "number",
            header: "Order",
            cell: ({ po_reference, vendor_reference }) => (
              <span>
                <span className="whitespace-nowrap">{po_reference}</span>
                {vendor_reference && (
                  <span className="block text-xs font-normal break-all text-muted">
                    {vendor_reference}
                  </span>
                )}
              </span>
            ),
          },
          ...(vendorId
            ? []
            : [
                {
                  key: "vendor",
                  header: "Vendor",
                  cell: ({ vendor_name }: PurchaseOrderRow) => (
                    <span className="min-w-0 break-words">{vendor_name}</span>
                  ),
                },
              ]),
          {
            key: "date",
            header: "Date",
            cell: ({ order_date }) => <DateText value={order_date} />,
          },
          {
            key: "delivery",
            header: "Deliver by",
            cell: ({ delivery_date, status }) => (
              <span className="max-md:text-end">
                <DateText value={delivery_date} />
                {delivery_date && awaited(status) && (
                  <span className="block">
                    <DeliveryText date={delivery_date} />
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "total",
            header: "Total",
            align: "end",
            cell: ({ total, currency }) => (
              <Money amount={total} currency={currency} />
            ),
          },
          {
            key: "status",
            header: "Status",
            cell: (order) => (
              <span className="flex flex-wrap gap-1.5 max-md:justify-end">
                <StatusBadge
                  kind="purchaseOrder"
                  status={order.status as StatusOf<"purchaseOrder">}
                />
                {order.email_status === "failed" && (
                  <Badge tone="bad">Email failed</Badge>
                )}
                {(order.status === "partial" || order.status === "received") &&
                  order.can_bill && <Badge tone="accent">Ready to bill</Badge>}
                {order.status === "partial" && (
                  <span className="w-full text-xs text-muted">
                    {receivedText(order)} received
                  </span>
                )}
              </span>
            ),
          },
        ]}
        rowName={({ po_reference }) => po_reference}
        actions={(order) => (
          <ActionMenu
            label={`Actions for ${order.po_reference}`}
            items={items(order)}
          />
        )}
        bulk={(rows) => (
          <Button
            size="sm"
            icon={Download}
            disabled={Boolean(busy)}
            onClick={() =>
              void actOnAll(rows, pdf, {
                name: ({ po_reference }) => po_reference,
                noun: "purchase order",
                done: "downloaded",
              })
            }
          >
            PDFs
          </Button>
        )}
        empty={{
          title: "No purchase orders yet",
          message: vendorId
            ? "Orders to this vendor show here."
            : "Write the first one to say what you want to buy.",
          action,
        }}
      >
        {!vendorId && <VendorFilter list={list} />}
      </DocumentList>
      {dialogs}
    </>
  );
}

/** What is ordered, per currency. None of it is owed until it is billed. */
function OnOrder({ totals }: { totals: readonly PurchaseOrderTotals[] }) {
  return (
    <FigureStrip
      label="On order"
      figures={[
        {
          label: "All orders",
          value: <MoneyList amounts={amountsOf(totals, "total")} />,
          note: plural(countOf(totals, "count"), "order"),
        },
        {
          label: "Pending approval",
          value: <MoneyList amounts={amountsOf(totals, "pending")} />,
          note: plural(countOf(totals, "pending_count"), "order"),
        },
        {
          label: "Not yet billed",
          value: <MoneyList amounts={amountsOf(totals, "unbilled")} />,
          note: plural(countOf(totals, "unbilled_count"), "order"),
        },
      ]}
    />
  );
}
