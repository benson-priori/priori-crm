import { Eye } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { PdfFrame } from "@/components/ui/PdfFrame";
import { errorMessage, isCancelled } from "@/lib/errors";
import { SECTIONS } from "@/lib/sections";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { getInvoicePdf, getNewestDraft } from "@/services/invoices";

/**
 * The organisation's own newest draft invoice as a PDF, with what is saved.
 * The API has no example document, and one is never made up here.
 */
export function DraftPreview() {
  const { can } = useOrganisation();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [pdf, setPdf] = useState<Blob>();
  if (!can(SECTIONS.invoices)) return null;

  const open = async () => {
    setBusy(true);
    try {
      const draft = await getNewestDraft();
      if (draft) setPdf((await getInvoicePdf(draft.id)).blob);
      else toast.error("There is no draft invoice to show it on yet.");
    } catch (error) {
      if (!isCancelled(error)) toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button size="sm" icon={Eye} pending={busy} onClick={() => void open()}>
        See it on a draft invoice
      </Button>
      {pdf && (
        <Dialog wide title="Your newest draft invoice" onClose={() => setPdf(undefined)}>
          <PdfFrame blob={pdf} title="Draft invoice" />
        </Dialog>
      )}
    </>
  );
}
