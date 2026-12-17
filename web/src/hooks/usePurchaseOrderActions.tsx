import {
  Ban,
  Check,
  Copy,
  Download,
  Mail,
  PackageCheck,
  Pencil,
  ReceiptText,
  SendHorizontal,
  Trash2,
  Undo2,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { EmailDialog } from "@/components/documents/EmailDialog";
import { BillDialog } from "@/components/purchase-orders/BillDialog";
import { ReceiveDialog } from "@/components/purchase-orders/ReceiveDialog";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { formatMoney } from "@/lib/formats";
import { isUntouched } from "@/lib/purchase-orders/quantities";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { downloadPdf } from "@/services/documents";
import {
  approvePurchaseOrder,
  cancelPurchaseOrder,
  deletePurchaseOrder,
  duplicatePurchaseOrder,
  getPurchaseOrder,
  markPurchaseOrderSent,
  rejectPurchaseOrder,
  submitPurchaseOrder,
  type PurchaseOrder,
  type PurchaseOrderRow,
} from "@/services/purchase-orders";

export type ActionOrder = Pick<
  PurchaseOrderRow,
  | "id"
  | "po_reference"
  | "status"
  | "can_bill"
  | "quantity_received"
  | "billed_total"
>;

/** What an order allows now. The API has the same rules and decides. */
export function orderAllows(
  order: ActionOrder,
  {
    manager,
    expenses,
    vendors,
  }: { manager: boolean; expenses: boolean; vendors: boolean }
) {
  const { status } = order;
  const is = (...statuses: string[]) => statuses.includes(status);
  return {
    // The form loads who it is for.
    edit: is("draft", "pending") && vendors,
    submit: is("draft"),
    approve: is("pending") && manager,
    receive: is("approved", "sent", "partial"),
    bill: order.can_bill && manager && expenses,
    email: is("approved", "sent", "partial") && manager,
    markSent: is("approved") && manager,
    cancel:
      is("pending", "approved", "sent") && isUntouched(order) && manager,
    remove: is("draft") && manager,
  };
}

/**
 * Everything that can be done to an order, for its row in a list and for its
 * own page. Render `dialogs` once on the page.
 */
export function usePurchaseOrderActions({
  onChanged,
  onDeleted = onChanged,
}: {
  onChanged: () => void;
  onDeleted?: () => void;
}) {
  const { can } = useOrganisation();
  const may = {
    manager: can({ role: "manager" }),
    expenses: can(SECTIONS.expenses),
    vendors: can(SECTIONS.vendors),
  };
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { busy, act, actOnAll } = useAction();
  const [emailing, setEmailing] = useState<ActionOrder>();
  const [open, setOpen] = useState<{
    what: "receive" | "bill";
    order: PurchaseOrder;
  }>();

  const changed = async (done: Promise<unknown>) => {
    if (await done) onChanged();
  };

  /**
   * The order as it is now. A row in a list does not have its lines or its
   * version, and may be behind.
   */
  const latest = async ({ id }: ActionOrder) =>
    (await act(id, () => getPurchaseOrder(id), ""))?.answer;

  const openWith = async (what: "receive" | "bill", row: ActionOrder) => {
    const order = await latest(row);
    if (order) setOpen({ what, order });
  };

  /** Ask first, about the order as it is now, then do it to that version. */
  const ask = async (
    row: ActionOrder,
    question: (order: PurchaseOrder) => Parameters<typeof confirm>[0],
    action: (order: PurchaseOrder) => Promise<unknown>,
    done: string
  ) => {
    const order = await latest(row);
    if (!order || !(await confirm(question(order)))) return;
    await changed(act(order.id, () => action(order), done));
  };
  const summary = ({ vendor, total, currency }: PurchaseOrder) =>
    `${vendor.vendor_name}, ${formatMoney(total, currency)}.`;

  const submit = (row: ActionOrder) =>
    ask(
      row,
      (order) => ({
        title: `Submit ${order.po_reference} for approval?`,
        body: `${summary(order)} A manager or an admin approves it before it is sent.`,
        confirmLabel: "Submit",
      }),
      submitPurchaseOrder,
      `${row.po_reference} is waiting for approval.`
    );
  const approve = (row: ActionOrder) =>
    ask(
      row,
      (order) => ({
        title: `Approve ${order.po_reference}?`,
        body: `${summary(order)} It can then be sent and received, and no longer changed.`,
        confirmLabel: "Approve",
      }),
      approvePurchaseOrder,
      `${row.po_reference} is approved.`
    );
  const reject = (row: ActionOrder) =>
    ask(
      row,
      (order) => ({
        title: `Send ${order.po_reference} back?`,
        body: "It becomes a draft again, to be changed and submitted once more.",
        confirmLabel: "Send back",
      }),
      rejectPurchaseOrder,
      `${row.po_reference} is a draft again.`
    );
  const cancel = (row: ActionOrder) =>
    ask(
      row,
      (order) => ({
        title: `Cancel ${order.po_reference}?`,
        body: `It stays in the list, and nothing can be received or billed on it.${order.sent_at ? " The vendor is not told: let them know yourself." : ""} You cannot undo this.`,
        confirmLabel: "Cancel order",
        cancelLabel: "Keep it",
        danger: true,
      }),
      cancelPurchaseOrder,
      `${row.po_reference} is cancelled.`
    );

  const markSent = (order: ActionOrder) =>
    changed(
      act(
        order.id,
        () => markPurchaseOrderSent(order.id),
        `${order.po_reference} is marked as sent.`
      )
    );

  const remove = async (order: ActionOrder) => {
    const yes = await confirm({
      title: `Delete ${order.po_reference}?`,
      body: "This draft is removed for good.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      order.id,
      () => deletePurchaseOrder(order.id),
      `${order.po_reference} is deleted.`
    );
    if (done) onDeleted();
  };

  const duplicate = async (order: ActionOrder) => {
    const done = await act(
      order.id,
      () => duplicatePurchaseOrder(order.id),
      "This is a new draft with the same lines."
    );
    if (done) void navigate(`/purchase-orders/${done.answer.new_po_id}`);
  };

  const pdf = (order: Pick<ActionOrder, "id" | "po_reference">) =>
    downloadPdf("purchase-orders", order.id, order.po_reference);

  const items = (order: ActionOrder): MenuItems => {
    const allows = orderAllows(order, may);
    return [
      allows.submit && {
        label: "Submit for approval",
        icon: SendHorizontal,
        onSelect: () => void submit(order),
      },
      allows.approve && {
        label: "Approve",
        icon: Check,
        onSelect: () => void approve(order),
      },
      allows.approve && {
        label: "Send back to draft",
        icon: Undo2,
        onSelect: () => void reject(order),
      },
      allows.receive && {
        label: "Receive items",
        icon: PackageCheck,
        onSelect: () => void openWith("receive", order),
      },
      allows.bill && {
        label: "Make expense",
        icon: ReceiptText,
        onSelect: () => void openWith("bill", order),
      },
      allows.email && {
        label: "Email to vendor",
        icon: Mail,
        onSelect: () => setEmailing(order),
      },
      allows.markSent && {
        label: "Mark as sent",
        icon: SendHorizontal,
        onSelect: () => void markSent(order),
      },
      allows.edit && {
        label: "Edit",
        icon: Pencil,
        to: `/purchase-orders/${order.id}/edit`,
      },
      {
        label: "Duplicate",
        icon: Copy,
        onSelect: () => void duplicate(order),
      },
      {
        label: "Download PDF",
        icon: Download,
        onSelect: () => void act(order.id, () => pdf(order), ""),
      },
      (allows.cancel || allows.remove) && { separator: true },
      allows.cancel && {
        label: "Cancel order",
        icon: Ban,
        danger: true,
        onSelect: () => void cancel(order),
      },
      allows.remove && {
        label: "Delete draft",
        icon: Trash2,
        danger: true,
        onSelect: () => void remove(order),
      },
    ];
  };

  const close = () => setOpen(undefined);
  const dialogs: ReactNode = (
    <>
      {emailing && (
        <EmailDialog
          at={{ path: `purchase-orders/${emailing.id}` }}
          reference={emailing.po_reference}
          note={
            emailing.status === "approved"
              ? "Sending it also marks this order as sent."
              : undefined
          }
          onClose={() => setEmailing(undefined)}
          onSent={() => {
            setEmailing(undefined);
            onChanged();
          }}
        />
      )}
      {open?.what === "receive" && (
        <ReceiveDialog
          order={open.order}
          onClose={close}
          onSaved={() => {
            close();
            onChanged();
          }}
        />
      )}
      {open?.what === "bill" && (
        <BillDialog
          order={open.order}
          onClose={close}
          onBilled={({ id }) => {
            close();
            void navigate(`/expenses/${id}`);
          }}
        />
      )}
    </>
  );

  return {
    busy,
    allows: (order: ActionOrder) => orderAllows(order, may),
    items,
    dialogs,
    actOnAll,
    pdf,
    submit,
    approve,
    email: setEmailing,
    receive: (order: ActionOrder) => void openWith("receive", order),
    bill: (order: ActionOrder) => void openWith("bill", order),
  };
}
