import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useNavigate } from "react-router-dom";

import { SalesQuoteLines } from "@/components/sales-desk/SalesQuoteLines";
import { SalesQuoteTotals } from "@/components/sales-desk/SalesQuoteTotals";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Picker } from "@/components/ui/Combobox";
import { Field, FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import {
  Checkbox,
  Input,
  Options,
  Select,
  Textarea,
} from "@/components/ui/Inputs";
import { Card } from "@/components/ui/Page";
import { FormError } from "@/components/ui/States";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { useWorkedOut } from "@/hooks/useWorkedOut";
import { errorMessage } from "@/lib/errors";
import { addDays } from "@/lib/formats";
import { camelPath, submitWith } from "@/lib/forms";
import { isZero, plainDecimal } from "@/lib/numbers";
import {
  newSalesQuote,
  salesQuoteSchema,
  salesQuoteToForm,
  toPreview,
  type SalesQuoteForm,
} from "@/lib/sales-desk/quote-form";
import { SECTIONS } from "@/lib/sections";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { searchOpenDeals, type DealRow } from "@/services/deals";
import {
  createSalesQuote,
  previewSalesQuote,
  updateSalesQuote,
  type SalesQuote,
} from "@/services/sales-quotes";

/** Writes a quote for a deal, or changes a draft. The API works out prices. */
export function SalesQuoteEditor({
  saved,
  deal: opened,
}: {
  /** The draft being changed. A new one when left out. */
  saved?: SalesQuote;
  /** The deal it is for, when that is known already. */
  deal: DealRow | undefined;
}) {
  const { context } = useOrganisation();
  const navigate = useNavigate();
  const toast = useToast();
  const [deal, setDeal] = useState(opened);
  /** A currency that was turned off cannot be used for anything new. */
  const currencyOf = (of: DealRow | undefined) =>
    of && context.currencies.includes(of.currency)
      ? of.currency
      : context.reportingCurrency;

  const form = useForm({
    resolver: zodResolver(salesQuoteSchema),
    defaultValues: saved
      ? salesQuoteToForm(saved)
      : newSalesQuote({
          dealId: opened?.id ?? "",
          currency: currencyOf(opened),
          validUntil: addDays(
            context.reportingDate,
            context.documents.quoteValidDays
          ),
        }),
  });
  const { errors, isDirty, isSubmitting } = form.formState;
  const markSaved = useUnsavedChanges(isDirty);
  const typed = useWatch({ control: form.control }) as SalesQuoteForm;
  const { currency } = typed;
  const live = useWorkedOut(toPreview(typed, saved?.id ?? null), previewSalesQuote);
  const totals = live.shown?.answer;
  const annualOff = totals && plainDecimal(totals.annual_discount_pct);

  const submit = submitWith(
    form,
    async (values) => {
      const quote = saved
        ? await updateSalesQuote(saved, values)
        : await createSalesQuote(values);
      markSaved();
      toast.success(`${quote.quote_number} is saved as a draft.`);
      void navigate(`${SECTIONS.deskQuotes.path}/${quote.id}`, {
        replace: true,
      });
    },
    camelPath
  );

  return (
    <form
      noValidate
      onSubmit={(event) => void submit(event)}
      className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]"
    >
      <div className="flex min-w-0 flex-col gap-4">
        <Card>
          <Field
            label="Deal"
            required
            error={errors.dealId?.message}
            hint={deal && `${deal.company.name} · ${deal.deal_number}`}
            className="mb-4"
          >
            {(control) => (
              <Picker
                control={{
                  ...control,
                  disabled: saved !== undefined,
                  placeholder: "Search open deals",
                }}
                selected={deal && { id: deal.id, label: deal.name }}
                source="open-deals"
                load={searchOpenDeals}
                none="No open deal matches."
                onSelect={({ deal: chosen }) => {
                  setDeal(chosen);
                  form.setValue("dealId", chosen.id, {
                    shouldDirty: true,
                    shouldValidate: true,
                  });
                  form.setValue("currency", currencyOf(chosen));
                }}
              />
            )}
          </Field>
          <FieldGrid>
            <FormField
              form={form}
              name="currency"
              label="Currency"
              hint={
                deal && deal.currency !== currency
                  ? `The deal is in ${deal.currency}.`
                  : undefined
              }
            >
              {(control) => (
                <Select {...control}>
                  <Options
                    options={[
                      ...new Set([
                        ...context.currencies,
                        ...(saved ? [saved.currency] : []),
                      ]),
                    ].map((value) => ({ value, label: value }))}
                  />
                </Select>
              )}
            </FormField>
            <FormField
              form={form}
              name="validUntil"
              label="Valid until"
              required
            >
              {(control) => (
                <Input {...control} type="date" min={context.reportingDate} />
              )}
            </FormField>
          </FieldGrid>
        </Card>
        <Card title="Products">
          <SalesQuoteLines
            form={form}
            currency={currency}
            annualDiscount={annualOff === "0" ? undefined : annualOff}
            priced={(place) => {
              // A price in the currency it was in before would be wrong.
              if (totals?.currency !== currency) return undefined;
              const at = live.shown?.asked.places.indexOf(place) ?? -1;
              return totals.lines[at];
            }}
          />
        </Card>
        <Card title="Notes" description="Printed on the quote.">
          <FormField form={form} name="notes" label="Notes">
            {(control) => <Textarea {...control} rows={3} />}
          </FormField>
        </Card>
      </div>
      <Card title="Summary" className="lg:sticky lg:top-18">
        <div className="flex flex-col gap-4">
          <div aria-live="polite">
            {live.error ? (
              <p className="text-sm text-bad">{errorMessage(live.error)}</p>
            ) : totals && !isZero(totals.list_total) ? (
              <SalesQuoteTotals totals={totals} stale={live.stale} />
            ) : (
              <p className="text-sm text-muted">
                The total shows here once a product is chosen.
              </p>
            )}
          </div>
          {deal?.currency === currency && deal.status === "open" && (
            <Checkbox
              {...form.register("updateDealValue")}
              label="Set the deal's value"
              hint="To what this quote comes to each year."
            />
          )}
          <FormError message={errors.root?.message} />
          <div className="flex flex-wrap gap-2 *:grow">
            <ButtonLink
              to={
                saved
                  ? `${SECTIONS.deskQuotes.path}/${saved.id}`
                  : SECTIONS.deskQuotes.path
              }
            >
              Cancel
            </ButtonLink>
            <Button type="submit" variant="primary" pending={isSubmitting}>
              Save draft
            </Button>
          </div>
        </div>
      </Card>
    </form>
  );
}
