import {
  Check,
  Copy,
  Download,
  Mail,
  Pencil,
  ReceiptText,
  SendHorizontal,
  Trash2,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { EmailDialog } from "@/components/documents/EmailDialog";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { downloadPdf } from "@/services/documents";
import {
  acceptQuote,
  convertQuote,
  deleteQuote,
  duplicateQuote,
  markQuoteSent,
  type QuoteRow,
} from "@/services/quotes";

export type ActionQuote = Pick<
  QuoteRow,
  "id" | "quote_reference" | "status" | "is_draft"
>;

/** What a quote allows now. The API has the same rules and decides. */
function quoteAllows(
  { status, is_draft }: ActionQuote,
  {
    manager,
    invoices,
    customers,
  }: { manager: boolean; invoices: boolean; customers: boolean }
) {
  const draft = status === "draft";
  const sent = status === "sent";
  return {
    // The form loads who it is for.
    edit: (draft || sent) && customers,
    markSent: draft,
    email: status !== "expired" && status !== "invoiced",
    accept: sent && manager,
    convert: (sent || status === "approved") && manager && invoices,
    remove: is_draft,
  };
}

/**
 * Everything that can be done to a quote, for its row in a list and for its
 * own page. Render `dialogs` once on the page.
 */
export function useQuoteActions({
  onChanged,
  onDeleted = onChanged,
}: {
  onChanged: () => void;
  onDeleted?: () => void;
}) {
  const { can } = useOrganisation();
  const manager = can({ role: "manager" });
  const invoices = can(SECTIONS.invoices);
  const customers = can(SECTIONS.customers);
  const allows = (quote: ActionQuote) =>
    quoteAllows(quote, { manager, invoices, customers });
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { busy, act, actOnAll } = useAction();
  const [emailing, setEmailing] = useState<ActionQuote>();

  const markSent = async (quote: ActionQuote) => {
    const done = await act(
      quote.id,
      () => markQuoteSent(quote.id),
      `${quote.quote_reference} is marked as sent.`
    );
    if (done) onChanged();
  };

  const accept = async (quote: ActionQuote) => {
    const done = await act(
      quote.id,
      () => acceptQuote(quote.id),
      `${quote.quote_reference} is accepted.`
    );
    if (done) onChanged();
  };

  const convert = async (quote: ActionQuote) => {
    const yes = await confirm({
      title: `Make an invoice from ${quote.quote_reference}?`,
      body: "A draft invoice is made with the same customer and lines. The quote can no longer be changed.",
      confirmLabel: "Make invoice",
    });
    if (!yes) return;
    const done = await act(
      quote.id,
      () => convertQuote(quote.id),
      "The invoice is made, as a draft. Check it, then send it."
    );
    if (done) void navigate(`/invoices/${done.answer.invoice_id}`);
  };

  const duplicate = async (quote: ActionQuote) => {
    const done = await act(
      quote.id,
      () => duplicateQuote(quote.id),
      "This is a new draft with the same lines."
    );
    if (done) void navigate(`/quotes/${done.answer.id}`);
  };

  const remove = async (quote: ActionQuote) => {
    const yes = await confirm({
      title: `Delete ${quote.quote_reference}?`,
      body: "It was never sent. It is removed for good.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      quote.id,
      () => deleteQuote(quote.id),
      `${quote.quote_reference} is deleted.`
    );
    if (done) onDeleted();
  };

  const pdf = (quote: ActionQuote) =>
    downloadPdf("quotes", quote.id, quote.quote_reference);

  const items = (quote: ActionQuote): MenuItems => {
    const now = allows(quote);
    return [
      now.convert && {
        label: "Make an invoice",
        icon: ReceiptText,
        onSelect: () => void convert(quote),
      },
      now.accept && {
        label: "Mark as accepted",
        icon: Check,
        onSelect: () => void accept(quote),
      },
      now.email && {
        label: "Email to customer",
        icon: Mail,
        onSelect: () => setEmailing(quote),
      },
      now.markSent && {
        label: "Mark as sent",
        icon: SendHorizontal,
        onSelect: () => void markSent(quote),
      },
      now.edit && {
        label: "Edit",
        icon: Pencil,
        to: `/quotes/${quote.id}/edit`,
      },
      {
        label: "Duplicate",
        icon: Copy,
        onSelect: () => void duplicate(quote),
      },
      {
        label: "Download PDF",
        icon: Download,
        onSelect: () => void act(quote.id, () => pdf(quote), ""),
      },
      now.remove && { separator: true },
      now.remove && {
        label: quote.status === "draft" ? "Delete draft" : "Delete",
        icon: Trash2,
        danger: true,
        onSelect: () => void remove(quote),
      },
    ];
  };

  const dialogs: ReactNode = emailing && (
    <EmailDialog
      at={{ path: `quotes/${emailing.id}` }}
      reference={emailing.quote_reference}
      note={
        emailing.status === "draft"
          ? "Sending it also marks this draft as sent."
          : undefined
      }
      onClose={() => setEmailing(undefined)}
      onSent={() => {
        setEmailing(undefined);
        onChanged();
      }}
    />
  );

  return {
    manager,
    allows,
    invoices,
    busy,
    items,
    dialogs,
    actOnAll,
    pdf,
    email: setEmailing,
    markSent,
    accept,
    convert,
  };
}
