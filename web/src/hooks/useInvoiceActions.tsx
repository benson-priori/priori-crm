import {
  Ban,
  Copy,
  Download,
  HandCoins,
  Mail,
  Pencil,
  SendHorizontal,
  Trash2,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { EmailDialog } from "@/components/documents/EmailDialog";
import { PaymentDialog } from "@/components/payments/PaymentDialog";
import { RECEIVED } from "@/components/payments/sides";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { downloadPdf } from "@/services/documents";
import {
  cancelInvoice,
  deleteInvoice,
  duplicateInvoice,
  markInvoiceSent,
  toPayable,
  type InvoiceRow,
} from "@/services/invoices";

export type ActionInvoice = Pick<
  InvoiceRow,
  | "id"
  | "invoice_reference"
  | "status"
  | "currency"
  | "total_due"
  | "balance_due"
  | "transaction_date"
>;

/** What an invoice allows now. The API has the same rules and decides. */
function invoiceAllows(
  { status, total_due, balance_due }: ActionInvoice,
  { manager, customers }: { manager: boolean; customers: boolean }
) {
  const draft = status === "draft";
  const live = status !== "canceled";
  const unpaid = balance_due === total_due;
  return {
    // The form loads who it is for.
    edit: live && unpaid && customers,
    markSent: draft,
    email: live,
    pay: live && !draft && manager,
    cancel: live && unpaid && manager,
    remove: draft && manager,
  };
}

/**
 * Everything that can be done to an invoice, for its row in a list and for
 * its own page. Render `dialogs` once on the page.
 */
export function useInvoiceActions({
  onChanged,
  onDeleted = onChanged,
}: {
  onChanged: () => void;
  onDeleted?: () => void;
}) {
  const { can } = useOrganisation();
  const manager = can({ role: "manager" });
  const customers = can(SECTIONS.customers);
  const allows = (invoice: ActionInvoice) =>
    invoiceAllows(invoice, { manager, customers });
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { busy, act, actOnAll } = useAction();
  const [emailing, setEmailing] = useState<ActionInvoice>();
  const [paying, setPaying] = useState<ActionInvoice>();

  const changed = async (done: Promise<unknown>) => {
    if (await done) onChanged();
  };

  const markSent = (invoice: ActionInvoice) =>
    changed(
      act(
        invoice.id,
        () => markInvoiceSent(invoice.id),
        `${invoice.invoice_reference} is marked as sent.`
      )
    );

  const cancel = async (invoice: ActionInvoice) => {
    const yes = await confirm({
      title: `Cancel ${invoice.invoice_reference}?`,
      body: "The customer no longer owes it and it leaves every total. It stays in the list. You cannot undo this.",
      confirmLabel: "Cancel invoice",
      cancelLabel: "Keep it",
      danger: true,
    });
    if (!yes) return;
    await changed(
      act(
        invoice.id,
        () => cancelInvoice(invoice.id),
        `${invoice.invoice_reference} is cancelled.`
      )
    );
  };

  const remove = async (invoice: ActionInvoice) => {
    const yes = await confirm({
      title: `Delete ${invoice.invoice_reference}?`,
      body: "This draft is removed for good. If it came from a quote, the quote can be invoiced again.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      invoice.id,
      () => deleteInvoice(invoice.id),
      `${invoice.invoice_reference} is deleted.`
    );
    if (done) onDeleted();
  };

  const duplicate = async (invoice: ActionInvoice) => {
    const done = await act(
      invoice.id,
      () => duplicateInvoice(invoice.id),
      "This is a new draft with the same lines."
    );
    if (done) void navigate(`/invoices/${done.answer.new_invoice_id}`);
  };

  const pdf = (invoice: ActionInvoice) =>
    downloadPdf("invoices", invoice.id, invoice.invoice_reference);

  const items = (invoice: ActionInvoice): MenuItems => {
    const now = allows(invoice);
    return [
      now.pay && {
        label: "Record payment",
        icon: HandCoins,
        onSelect: () => setPaying(invoice),
      },
      now.email && {
        label: "Email to customer",
        icon: Mail,
        onSelect: () => setEmailing(invoice),
      },
      now.markSent && {
        label: "Mark as sent",
        icon: SendHorizontal,
        onSelect: () => void markSent(invoice),
      },
      now.edit && {
        label: "Edit",
        icon: Pencil,
        to: `/invoices/${invoice.id}/edit`,
      },
      {
        label: "Duplicate",
        icon: Copy,
        onSelect: () => void duplicate(invoice),
      },
      {
        label: "Download PDF",
        icon: Download,
        onSelect: () => void act(invoice.id, () => pdf(invoice), ""),
      },
      (now.cancel || now.remove) && { separator: true },
      now.cancel && {
        label: "Cancel invoice",
        icon: Ban,
        danger: true,
        onSelect: () => void cancel(invoice),
      },
      now.remove && {
        label: "Delete draft",
        icon: Trash2,
        danger: true,
        onSelect: () => void remove(invoice),
      },
    ];
  };

  const dialogs: ReactNode = (
    <>
      {emailing && (
        <EmailDialog
          at={{ path: `invoices/${emailing.id}` }}
          reference={emailing.invoice_reference}
          note={
            emailing.status === "draft"
              ? "Sending it also marks this draft as sent, and the customer then owes it."
              : undefined
          }
          onClose={() => setEmailing(undefined)}
          onSent={() => {
            setEmailing(undefined);
            onChanged();
          }}
        />
      )}
      {paying && (
        <PaymentDialog
          side={RECEIVED}
          document={toPayable(paying)}
          onClose={() => setPaying(undefined)}
          onSaved={() => {
            setPaying(undefined);
            onChanged();
          }}
        />
      )}
    </>
  );

  return {
    manager,
    allows,
    busy,
    items,
    dialogs,
    actOnAll,
    pdf,
    email: setEmailing,
    pay: setPaying,
    markSent,
  };
}
