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

const schema = z.object({
  exchangeRate: optionalDecimal({ places: 6, positive: true }),
});

interface Rated {
  /** "invoice" or "expense". */
  noun: string;
  reference: string;
  currency: string;
  exchange_rate?: string | null | undefined;
  status: string;
  /** Null goes back to the rate in Settings. */
  save: (rate: string | null) => Promise<unknown>;
}

/** What its currency is in shillings, for the VAT report. */
export function ExchangeRateCard({
  document,
  onChanged,
}: {
  document: Rated;
  onChanged: () => void;
}) {
  const { context, can } = useOrganisation();
  const [editing, setEditing] = useState(false);
  const { noun, currency, exchange_rate: own } = document;
  const settings = context.kesRates[currency];
  const rate = own ?? settings;
  return (
    <Card
      title="Exchange rate"
      actions={
        can({ role: "manager" }) &&
        document.status !== "canceled" && (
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
          ? `Set for this ${noun}. The VAT report uses it.`
          : rate
            ? `Estimated with the rate in Settings. The VAT report uses it until you set the rate of this ${noun}.`
            : `Set one so the VAT report can count this ${noun}.`}
      </p>
      {editing && (
        <RateDialog
          document={document}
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
  document,
  settings,
  onClose,
  onSaved,
}: {
  document: Rated;
  settings: string | undefined;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      exchangeRate: document.exchange_rate
        ? plainDecimal(document.exchange_rate)
        : "",
    },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(form, async ({ exchangeRate }) => {
    await document.save(exchangeRate);
    toast.success("The exchange rate is saved.");
    onSaved();
  });
  return (
    <Dialog
      title={`Exchange rate of ${document.reference}`}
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
        label={`Shillings for 1 ${document.currency}`}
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
