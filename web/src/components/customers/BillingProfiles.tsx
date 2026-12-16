import { zodResolver } from "@hookform/resolvers/zod";
import { Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { BillingFields } from "@/components/settings/BillingFields";
import { Badge } from "@/components/ui/Badge";
import { Button, IconButton } from "@/components/ui/Button";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { Money } from "@/components/ui/Figures";
import { Options, Select } from "@/components/ui/Inputs";
import { Card } from "@/components/ui/Page";
import { FormError } from "@/components/ui/States";
import { useAction } from "@/hooks/useAction";
import { currencyName } from "@/lib/currencies";
import { billingSchema, billingToForm } from "@/lib/customers/profile";
import { camelPath, submitWith } from "@/lib/forms";
import { isZero } from "@/lib/numbers";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  addBillingProfile,
  syncBillingProfile,
  updateBillingProfile,
  type BillingProfile,
  type Customer,
} from "@/services/customers";

/** The currencies a customer can be billed in, and the terms in each. */
export function BillingProfiles({
  customer,
  onChanged,
}: {
  customer: Customer;
  onChanged: () => void;
}) {
  const { context, can } = useOrganisation();
  const { busy, act } = useAction();
  const [open, setOpen] = useState<BillingProfile | "new">();
  const profiles = customer.billing_profiles ?? [];
  const missing = context.currencies.filter(
    (code) => !profiles.some((profile) => profile.currency === code)
  );
  const desk = can({ modules: ["sales_desk"] });

  const dialog = {
    onClose: () => setOpen(undefined),
    onSaved: () => {
      setOpen(undefined);
      onChanged();
    },
  };

  const confirm = async ({ currency }: BillingProfile) => {
    const done = await act(
      currency,
      () => syncBillingProfile(customer.id, currency),
      `The ${currency} billing details are confirmed.`
    );
    if (done) onChanged();
  };

  return (
    <Card
      title="Billing"
      actions={
        missing.length > 0 &&
        customer.status !== "deleted" && (
          <Button
            size="sm"
            variant="ghost"
            icon={Plus}
            onClick={() => setOpen("new")}
          >
            Add currency
          </Button>
        )
      }
    >
      <ul className="flex flex-col divide-y divide-line text-sm">
        {profiles.map((profile) => (
          <li key={profile.id} className="py-3 first:pt-0 last:pb-0">
            <div className="flex items-center gap-2">
              <span className="font-medium text-head">{profile.currency}</span>
              {profile.currency === customer.currency && (
                <Badge>Their own</Badge>
              )}
              {!context.currencies.includes(profile.currency) && (
                <Badge tone="warn">Turned off</Badge>
              )}
              <IconButton
                icon={Pencil}
                size="sm"
                className="ms-auto"
                label={`Change billing in ${profile.currency}`}
                onClick={() => setOpen(profile)}
              />
            </div>
            <p className="text-muted">
              {profile.payment_terms} · {profile.tax_treatment}
            </p>
            <p className="text-muted">
              {isZero(profile.credit_limit) ? (
                "No credit limit"
              ) : (
                <>
                  Credit limit{" "}
                  <Money
                    amount={profile.credit_limit}
                    currency={profile.currency}
                  />
                </>
              )}
            </p>
            {desk && (
              <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                {profile.synced ? (
                  "Confirmed with accounting"
                ) : (
                  <>
                    Not confirmed with accounting
                    <Button
                      size="sm"
                      pending={busy === profile.currency}
                      onClick={() => void confirm(profile)}
                    >
                      Confirm
                    </Button>
                  </>
                )}
              </p>
            )}
          </li>
        ))}
      </ul>
      {open === "new" ? (
        <AddCurrencyDialog
          customer={customer}
          currencies={missing}
          {...dialog}
        />
      ) : (
        open && <TermsDialog customer={customer} profile={open} {...dialog} />
      )}
    </Card>
  );
}

interface DialogProps {
  customer: Customer;
  onClose: () => void;
  onSaved: () => void;
}

/** One more currency. It starts with the terms in Settings. */
function AddCurrencyDialog({
  customer,
  currencies,
  onClose,
  onSaved,
}: DialogProps & { currencies: readonly string[] }) {
  const { busy, act } = useAction();
  const [currency, setCurrency] = useState(currencies[0] ?? "");
  const add = async () => {
    const done = await act(
      currency,
      () => addBillingProfile(customer.id, { currency }),
      `They can now be billed in ${currency}.`
    );
    if (done) onSaved();
  };
  return (
    <Dialog
      title="Add a currency"
      onClose={onClose}
      busy={Boolean(busy)}
      onSubmit={(event) => {
        event.preventDefault();
        void add();
      }}
      footer={
        <DialogActions
          confirmLabel="Add currency"
          onCancel={onClose}
          pending={Boolean(busy)}
        />
      }
    >
      <Field
        label="Currency"
        hint="It starts with the terms in Settings. You can change them afterwards."
      >
        {(control) => (
          <Select
            {...control}
            value={currency}
            onChange={(event) => setCurrency(event.target.value)}
          >
            <Options
              options={currencies.map((code) => ({
                value: code,
                label: `${code}, ${currencyName(code)}`,
              }))}
            />
          </Select>
        )}
      </Field>
    </Dialog>
  );
}

function TermsDialog({
  customer,
  profile,
  onClose,
  onSaved,
}: DialogProps & { profile: BillingProfile }) {
  const { currency } = profile;
  const toast = useToast();
  const form = useForm({
    resolver: zodResolver(billingSchema),
    defaultValues: billingToForm(profile),
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (terms) => {
      await updateBillingProfile(customer.id, profile, terms);
      toast.success(`Billing in ${currency} is saved.`);
      onSaved();
    },
    camelPath
  );
  return (
    <Dialog
      title={`Billing in ${currency}`}
      wide
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel="Save"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <BillingFields form={form} name="" currency={currency} />
      <p className="text-sm text-muted">
        New quotes and invoices start with these. Ones already written stay as
        they are. A credit limit of 0 is no limit.
      </p>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
