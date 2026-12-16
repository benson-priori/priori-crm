import { zodResolver } from "@hookform/resolvers/zod";
import { Pencil } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/Button";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { Card } from "@/components/ui/Page";
import { FormError } from "@/components/ui/States";
import { submitWith } from "@/lib/forms";
import { optionalDecimal, plainDecimal } from "@/lib/numbers";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { setExchangeRate, type Invoice } from "@/services/invoices";

const schema = z.object({
  exchangeRate: optionalDecimal({ places: 6, positive: true }),
});

/** What its currency is in shillings, for the VAT report. */
export function ExchangeRateCard({
  invoice,
  onChanged,
}: {
  invoice: Invoice;
  onChanged: () => void;
}) {
  const { context, can } = useOrganisation();
  const [editing, setEditing] = useState(false);
  const { currency, exchange_rate: own } = invoice;
  const settings = context.kesRates[currency];
  const rate = own ?? settings;
  return (
    <Card
      title="Exchange rate"
      actions={
        can({ role: "manager" }) &&
        invoice.status !== "canceled" && (
          <Button
            size="sm"
            variant="ghost"
            icon={Pencil}
            onClick={() => setEditing(true)}
          >
            Change
          </Button>
        )
      }
    >
      <p className="text-sm text-head">
        {rate ? `1 ${currency} is KES ${plainDecimal(rate)}` : "There is none."}
      </p>
      <p className="mt-1 text-xs text-muted">
        {own
          ? "Set for this invoice. The VAT report uses it."
          : rate
            ? "Estimated with the rate in Settings. The VAT report uses it until you set the rate of this invoice."
            : "Set one so the VAT report can count this invoice."}
      </p>
      {editing && (
        <RateDialog
          invoice={invoice}
          settings={settings}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            onChanged();
          }}
        />
      )}
    </Card>
  );
}

function RateDialog({
  invoice,
  settings,
  onClose,
  onSaved,
}: {
  invoice: Invoice;
  settings: string | undefined;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      exchangeRate: invoice.exchange_rate
        ? plainDecimal(invoice.exchange_rate)
        : "",
    },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(form, async ({ exchangeRate }) => {
    await setExchangeRate(invoice, exchangeRate);
    toast.success("The exchange rate is saved.");
    onSaved();
  });
  return (
    <Dialog
      title={`Exchange rate of ${invoice.invoice_reference}`}
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Save rate"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <FormField
        form={form}
        name="exchangeRate"
        label={`Shillings for 1 ${invoice.currency}`}
        hint={
          settings
            ? `Empty uses ${plainDecimal(settings)} from Settings, as an estimate.`
            : "Empty leaves it without a rate."
        }
      >
        {(control) => (
          <Input {...control} inputMode="decimal" className="figures" />
        )}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
