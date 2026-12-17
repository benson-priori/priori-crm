import {
  Check,
  Mail,
  PackageCheck,
  Pencil,
  ReceiptText,
  SendHorizontal,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { AttachmentsCard } from "@/components/documents/AttachmentsCard";
import {
  DocumentView,
  StatusSteps,
  Timeline,
} from "@/components/documents/DocumentView";
import { PartyCard } from "@/components/documents/PartyCard";
import { DeliveryText } from "@/components/purchase-orders/DeliveryText";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Facts, FigureStrip } from "@/components/ui/Facts";
import { DateText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { vendorStatementPage } from "@/components/vendors/vendor-statement";
import { usePurchaseOrderActions } from "@/hooks/usePurchaseOrderActions";
import { useResource } from "@/hooks/useResource";
import { plainDecimal } from "@/lib/numbers";
import { orderProgress, receivedText } from "@/lib/purchase-orders/quantities";
import { SECTIONS } from "@/lib/sections";
import type { StatusOf } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import {
  getPurchaseOrder,
  type PurchaseOrder,
} from "@/services/purchase-orders";

const MAX_MEGABYTES = 10;

export default function PurchaseOrderPage() {
  const { id = "" } = useParams();
  const order = useResource(`purchase-orders/${id}`, (signal) =>
    getPurchaseOrder(id, signal)
  );
  return (
    <ResourceView resource={order}>
      {(data) => <OrderRecord order={data} onChanged={order.reload} />}
    </ResourceView>
  );
}

function OrderRecord({
  order,
  onChanged,
}: {
  order: PurchaseOrder;
  onChanged: () => void;
}) {
  const { can } = useOrganisation();
  const navigate = useNavigate();
  const actions = usePurchaseOrderActions({
    onChanged,
    onDeleted: () => void navigate("/purchase-orders", { replace: true }),
  });
  const { busy, items, dialogs } = actions;
  const { currency, vendor, status, delivery_date: delivery } = order;
  const allows = actions.allows(order);
  const awaited = allows.receive;
  const arrived = status === "partial" || status === "received";

  return (
    <>
      <PageHeader
        title={order.po_reference}
        badge={
          <>
            <StatusBadge
              kind="purchaseOrder"
              status={status as StatusOf<"purchaseOrder">}
            />
            {arrived && order.can_bill && (
              <Badge tone="accent">Ready to bill</Badge>
            )}
            {order.email_status === "failed" && (
              <Badge tone="bad">Email failed</Badge>
            )}
          </>
        }
        description={vendor.vendor_name}
        actions={
          <>
            {allows.edit && (
              <ButtonLink
                icon={Pencil}
                to={`/purchase-orders/${order.id}/edit`}
              >
                Edit
              </ButtonLink>
            )}
            {allows.submit && (
              <Button
                icon={SendHorizontal}
                variant="primary"
                onClick={() => void actions.submit(order)}
              >
                Submit for approval
              </Button>
            )}
            {allows.approve && (
              <Button
                icon={Check}
                variant="primary"
                onClick={() => void actions.approve(order)}
              >
                Approve
              </Button>
            )}
            {allows.email && !arrived && (
              <Button
                icon={Mail}
                variant={status === "approved" ? "primary" : "secondary"}
                onClick={() => actions.email(order)}
              >
                Email
              </Button>
            )}
            {allows.receive && (
              <Button
                icon={PackageCheck}
                variant={status === "sent" ? "primary" : "secondary"}
                onClick={() => actions.receive(order)}
              >
                Receive
              </Button>
            )}
            {allows.bill && arrived && (
              <Button
                icon={ReceiptText}
                variant="primary"
                onClick={() => actions.bill(order)}
              >
                Make expense
              </Button>
            )}
            <ActionMenu
              size="md"
              label={`Actions for ${order.po_reference}`}
              items={items(order)}
            />
          </>
        }
      />
      <div aria-busy={Boolean(busy)}>
        {status !== "canceled" && (
          <StatusSteps {...orderProgress(order)} />
        )}
        <FigureStrip
          label="Progress"
          figures={[
            {
              label: "Order total",
              value: <Money amount={order.total} currency={currency} />,
            },
            {
              label: "Received",
              value: <span className="figures">{receivedText(order)}</span>,
              note: "items",
            },
            {
              label: "Billed",
              value: <Money amount={order.billed_total} currency={currency} />,
            },
            {
              label: "Deliver by",
              value: <DateText value={delivery} />,
              note: delivery && awaited && <DeliveryText date={delivery} />,
            },
          ]}
        />
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
          <DocumentView
            document={{
              ...order,
              total_due: order.total,
              vat_enabled: order.vat_enabled ?? false,
            }}
            progress={[
              {
                key: "received",
                header: "Received",
                align: "end",
                cell: ({ quantity_received }) =>
                  plainDecimal(quantity_received),
              },
              {
                key: "billed",
                header: "Billed",
                align: "end",
                cell: ({ quantity_billed }) => plainDecimal(quantity_billed),
              },
            ]}
            details={
              <Facts
                facts={[
                  {
                    label: "Order date",
                    value: <DateText value={order.order_date} />,
                  },
                  { label: "Currency", value: currency },
                  {
                    label: "Their quote number",
                    value: order.vendor_reference,
                  },
                ]}
              />
            }
          />
          <div className="flex min-w-0 flex-col gap-4">
            <Expenses order={order} linked={can(SECTIONS.expenses)} />
            <Deliveries order={order} />
            <PartyCard
              title="Vendor"
              {...(can(SECTIONS.vendors) && {
                to: `/vendors/${vendor.id}`,
                statement: vendorStatementPage(vendor.id),
              })}
              name={vendor.vendor_name}
              email={vendor.email}
              phone={vendor.phone_primary}
              square
            />
            <AttachmentsCard
              to={`purchase-orders/${order.id}`}
              files={order.documents ?? []}
              maxMegabytes={MAX_MEGABYTES}
              onChanged={onChanged}
            />
            <Card title="History">
              <Timeline
                events={[
                  { label: "Made", at: order.created_at },
                  { label: "Submitted", at: order.submitted_at },
                  { label: "Approved", at: order.approved_at },
                  { label: "Sent", at: order.sent_at },
                  { label: "Cancelled", at: order.canceled_at },
                ]}
              />
            </Card>
          </div>
        </div>
      </div>
      {dialogs}
    </>
  );
}

/** The expenses made from it: what is really owed. */
function Expenses({ order, linked }: { order: PurchaseOrder; linked: boolean }) {
  const { expenses = [], currency } = order;
  if (expenses.length === 0) return null;
  return (
    <Card title="Expenses">
      <ul className="flex flex-col divide-y divide-line text-sm">
        {expenses.map((expense) => (
          <li key={expense.id} className="py-2.5 first:pt-0 last:pb-0">
            <div className="flex items-center justify-between gap-2">
              {linked ? (
                <Link
                  to={`/expenses/${expense.id}`}
                  className="text-accent hover:underline"
                >
                  {expense.expense_reference}
                </Link>
              ) : (
                <span className="text-head">{expense.expense_reference}</span>
              )}
              <StatusBadge
                kind="expense"
                status={expense.status as StatusOf<"expense">}
              />
            </div>
            <div className="mt-1 flex justify-between gap-2 text-xs text-muted">
              <DateText value={expense.expense_date} />
              <Money amount={expense.total_due} currency={currency} />
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** What arrived, and when. */
function Deliveries({ order }: { order: PurchaseOrder }) {
  const { receipts = [], line_items: lines = [] } = order;
  if (receipts.length === 0) return null;
  const nameOf = (id: string) =>
    lines.find((line) => line.id === id)?.item_name ?? "Item";
  return (
    <Card title="Deliveries">
      <ul className="flex flex-col divide-y divide-line text-sm">
        {receipts.map((receipt) => (
          <li key={receipt.id} className="py-2.5 first:pt-0 last:pb-0">
            <p className="font-medium text-head">
              <DateText value={receipt.received_on} />
            </p>
            <ul className="text-xs text-muted">
              {receipt.lines.map(({ po_line_id, quantity }) => (
                <li key={po_line_id} className="break-words">
                  {plainDecimal(quantity)} × {nameOf(po_line_id)}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </Card>
  );
}
