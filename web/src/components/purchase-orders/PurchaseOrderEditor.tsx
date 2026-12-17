import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { useNavigate } from "react-router-dom";

import { DocumentEditor } from "@/components/documents/DocumentEditor";
import { useAction } from "@/hooks/useAction";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { useVendorField } from "@/hooks/useVendorField";
import {
  documentSchema,
  documentToForm,
  isBlankLine,
  newDocument,
  type DocumentValues,
} from "@/lib/documents/form";
import { startingTax } from "@/lib/documents/tax";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  submitPurchaseOrder,
  type PurchaseOrder,
} from "@/services/purchase-orders";
import type { Vendor } from "@/services/vendors";

/** Days to deliver in, unless another date is chosen. */
const DELIVERY_DAYS = 7;

const schema = documentSchema({
  missingParty: "Choose a vendor.",
  dueTooEarly: "The delivery cannot be before the order date.",
  dueOptional: true,
});

/** Writes or changes a purchase order. */
export function PurchaseOrderEditor({
  saved,
  vendor: opened,
  save,
}: {
  /** The one being changed. Left out for a new one. */
  saved?: PurchaseOrder;
  /** Who it is for, when that is known already. */
  vendor: Vendor | undefined;
  save: (values: DocumentValues) => Promise<PurchaseOrder>;
}) {
  const { context } = useOrganisation();
  const navigate = useNavigate();
  const toast = useToast();
  const { act } = useAction();
  const start = opened?.currency ?? context.currencies[0] ?? "KES";
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: saved
      ? documentToForm(saved, {
          partyId: saved.vendor_id,
          date: saved.order_date,
          dueDate: saved.delivery_date ?? "",
          reference: saved.vendor_reference ?? "",
        })
      : {
          ...newDocument({
            today: context.reportingDate,
            currency: start,
            days: DELIVERY_DAYS,
            tax: startingTax(start),
            terms: context.documents.purchaseOrderTerms,
          }),
          partyId: opened?.id ?? "",
        },
  });
  const { errors, isDirty, isSubmitted } = form.formState;
  const markSaved = useUnsavedChanges(isDirty);
  const currency = useWatch({ control: form.control, name: "currency" });

  const { vendor, field, dialog } = useVendorField({
    opened,
    onChoose: (next) => {
      form.setValue("partyId", next.id, {
        shouldDirty: true,
        shouldValidate: isSubmitted,
      });
      form.setValue("currency", next.currency, { shouldDirty: true });
      form.getValues("lines").forEach((line, place) => {
        if (isBlankLine(line))
          form.setValue(`lines.${place}.taxType`, startingTax(next.currency));
      });
    },
  });

  const onSave = async (values: DocumentValues, alsoSubmit: boolean) => {
    const next = await save(values);
    markSaved();
    // It is saved either way: if submitting fails, its page says it is a draft.
    if (alsoSubmit) {
      await act(
        next.id,
        () => submitPurchaseOrder(next),
        "The order is saved and waiting for approval."
      );
    } else {
      toast.success("The order is saved.");
    }
    void navigate(`/purchase-orders/${next.id}`, { replace: true });
  };

  const pending = saved?.status === "pending";
  return (
    <>
      <DocumentEditor
        path="purchase-orders"
        form={form}
        words={{
          party: "Vendor",
          date: "Order date",
          dueDate: "Deliver by",
          reference: "Their quote number",
        }}
        party={field(errors.partyId?.message)}
        currencies={[currency]}
        currencyLocked
        currencyHint={
          vendor ? "It is the vendor’s own." : "It follows the vendor."
        }
        vatRate={saved?.vat_enabled ? (saved.vat_rate ?? null) : null}
        startTax={startingTax(currency)}
        catalogue={false}
        dueOptional
        percentOnly
        issued={pending}
        issueLabel="Save and submit for approval"
        note={
          pending &&
          "This order is waiting for approval. It stays so, and what is approved is the order with your changes."
        }
        cancelTo={
          saved ? `/purchase-orders/${saved.id}` : "/purchase-orders"
        }
        onSave={onSave}
      />
      {dialog}
    </>
  );
}
