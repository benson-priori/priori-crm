import {
  Check,
  CloudUpload,
  Copy,
  Download,
  ExternalLink,
  Mail,
  Pencil,
  Printer,
  SendHorizontal,
  Trash2,
  X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { EmailDialog } from "@/components/documents/EmailDialog";
import { PrintDialog } from "@/components/documents/PrintDialog";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { usePageLink } from "@/hooks/usePageLink";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { downloadFile } from "@/services/files";
import {
  deleteSalesQuote,
  doToSalesQuote,
  SALES_QUOTES,
  salesQuotePdf,
  type SalesQuote,
  type SalesQuoteRow,
} from "@/services/sales-quotes";

const PATH = SECTIONS.deskQuotes.path;

/** What a quote allows now. The API has the same rules and decides. */
export function salesQuoteAllows(quote: SalesQuote | SalesQuoteRow) {
  const { status } = quote;
  const full = "can_edit" in quote ? quote : undefined;
  // One that ran out was a draft or was sent. Only the whole quote says which.
  const late = status === "expired" && full !== undefined;
  const draft = status === "draft" || (late && full.can_edit);
  const sent = status === "sent" || (late && !full.can_edit);
  return {
    edit: draft,
    remove: draft,
    markSent: status === "draft",
    email: status === "draft" || status === "sent" || status === "accepted",
    answer: sent,
    sync: status === "accepted",
    duplicate: full?.can_duplicate ?? true,
  };
}

/**
 * Everything that can be done to a Sales Desk quote, for its row and its own
 * page. Render `dialogs` once on the page.
 */
export function useSalesQuoteActions({
  onChanged,
  onDeleted = () => onChanged(),
}: {
  /** Gets the quote as it is now, when the API sent it. */
  onChanged: (quote?: SalesQuote) => void;
  onDeleted?: () => void;
}) {
  const { can } = useOrganisation();
  const link = usePageLink();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { busy, act } = useAction();
  const [open, setOpen] = useState<{
    what: "email" | "print";
    quote: SalesQuoteRow;
  }>();
  /** Syncing makes a quote for a customer, so it needs both. */
  const canSync = can(SECTIONS.customers) && can(SECTIONS.quotes);
  /** Deleting is for good, so the API leaves it to managers and admins. */
  const canDelete = can({ role: "manager" });

  const run = async (
    { id }: SalesQuoteRow,
    action: "mark-sent" | "accept" | "decline" | "sync",
    done: string | ((quote: SalesQuote) => string)
  ) => {
    const saved = await act(id, () => doToSalesQuote(id, action), done);
    if (saved) onChanged(saved.answer);
  };

  const markSent = (quote: SalesQuoteRow) =>
    run(quote, "mark-sent", `${quote.quote_number} is marked as sent.`);

  const accept = (quote: SalesQuoteRow) =>
    run(quote, "accept", `${quote.quote_number} is accepted.`);

  const decline = async (quote: SalesQuoteRow) => {
    const yes = await confirm({
      title: `Mark ${quote.quote_number} as declined?`,
      body: `It cannot be accepted after this. The deal stays open, so you can send another quote.`,
      confirmLabel: "Mark as declined",
      danger: true,
    });
    if (yes) {
      await run(quote, "decline", `${quote.quote_number} is declined.`);
    }
  };

  const sync = async (quote: SalesQuoteRow) => {
    const yes = await confirm({
      title: `Sync ${quote.quote_number} to Business Central?`,
      body: `A draft quote in ${quote.currency} is made for ${quote.company.name} to check and send. If they are not a customer yet, they become one.`,
      confirmLabel: "Sync",
    });
    if (yes) {
      await run(
        quote,
        "sync",
        ({ synced_quote }) =>
          `It is ${synced_quote?.quote_reference ?? "a draft"} in Business Central.`
      );
    }
  };

  const duplicate = async ({ id }: SalesQuoteRow) => {
    const done = await act(
      id,
      () => doToSalesQuote(id, "duplicate"),
      "This is a new draft with the same lines, at today's prices."
    );
    if (done) void navigate(`${PATH}/${done.answer.id}`);
  };

  const remove = async (quote: SalesQuoteRow) => {
    const yes = await confirm({
      title: `Delete ${quote.quote_number}?`,
      body: "This draft is removed for good.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      quote.id,
      () => deleteSalesQuote(quote.id),
      `${quote.quote_number} is deleted.`
    );
    if (done) onDeleted();
  };

  const items = (quote: SalesQuote | SalesQuoteRow): MenuItems => {
    const allows = salesQuoteAllows(quote);
    const synced =
      quote.synced_quote &&
      link(SECTIONS.quotes, undefined, `/${quote.synced_quote.id}`);
    return [
      synced
        ? {
            label: "Open in Business Central",
            icon: ExternalLink,
            to: synced,
          }
        : null,
      allows.sync &&
        canSync && {
          label: "Sync to Business Central",
          icon: CloudUpload,
          onSelect: () => void sync(quote),
        },
      allows.answer && {
        label: "Mark as accepted",
        icon: Check,
        onSelect: () => void accept(quote),
      },
      allows.answer && {
        label: "Mark as declined",
        icon: X,
        onSelect: () => void decline(quote),
      },
      allows.email && {
        label: "Email to the company",
        icon: Mail,
        onSelect: () => setOpen({ what: "email", quote }),
      },
      allows.markSent && {
        label: "Mark as sent",
        icon: SendHorizontal,
        onSelect: () => void markSent(quote),
      },
      allows.edit && {
        label: "Edit",
        icon: Pencil,
        to: `${PATH}/${quote.id}/edit`,
      },
      allows.duplicate && {
        label: "Duplicate",
        icon: Copy,
        onSelect: () => void duplicate(quote),
      },
      {
        label: "Print",
        icon: Printer,
        onSelect: () => setOpen({ what: "print", quote }),
      },
      {
        label: "Download PDF",
        icon: Download,
        onSelect: () =>
          void act(
            quote.id,
            () =>
              downloadFile(
                salesQuotePdf(quote.id),
                `${quote.quote_number}.pdf`
              ),
            ""
          ),
      },
      allows.remove && canDelete && { separator: true },
      allows.remove &&
        canDelete && {
          label: "Delete draft",
          icon: Trash2,
          danger: true,
          onSelect: () => void remove(quote),
        },
    ];
  };

  const close = () => setOpen(undefined);
  const dialogs: ReactNode =
    open &&
    (open.what === "print" ? (
      <PrintDialog
        at={salesQuotePdf(open.quote.id)}
        title={open.quote.quote_number}
        onClose={close}
      />
    ) : (
      <EmailDialog
        at={{ path: `${SALES_QUOTES}/${open.quote.id}` }}
        reference={open.quote.quote_number}
        note={
          open.quote.status === "draft"
            ? "Sending it also marks this draft as sent."
            : undefined
        }
        onClose={close}
        onSent={() => {
          close();
          onChanged();
        }}
      />
    ));

  return {
    busy,
    items,
    dialogs,
    canSync,
    accept,
    sync,
    email: (quote: SalesQuoteRow) => setOpen({ what: "email", quote }),
  };
}
