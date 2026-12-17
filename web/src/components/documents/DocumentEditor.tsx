import { Info } from "lucide-react";
import type { ReactNode } from "react";
import { useFormState, useWatch } from "react-hook-form";

import type { EditorForm } from "@/components/documents/editor-form";
import { LineItems } from "@/components/documents/LineItems";
import { TotalsBlock } from "@/components/documents/TotalsBlock";
import { Button, ButtonLink } from "@/components/ui/Button";
import { FieldGrid } from "@/components/ui/Field";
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
import { useDocumentTotals } from "@/hooks/useDocumentTotals";
import { documentField, type DocumentValues } from "@/lib/documents/form";
import type { TaxType } from "@/lib/documents/tax";
import { errorMessage } from "@/lib/errors";
import { submitWith } from "@/lib/forms";
import { plainDecimal } from "@/lib/numbers";
import { toPercent } from "@/lib/settings/changes";
import type { DocumentPath } from "@/services/documents";

export interface EditorWords {
  /** "Customer" or "Vendor". */
  party: string;
  date: string;
  dueDate: string;
  reference: string;
}

/**
 * Writes or changes a quote, an invoice or an order. What is special about
 * one of them comes from outside: who it is for, the currencies it can be
 * in, and what its buttons do.
 */
export function DocumentEditor({
  path,
  form,
  words,
  party,
  currencies,
  currencyHint,
  currencyLocked = false,
  onCurrency,
  onDate,
  exchangeRate,
  vatRate = null,
  startTax,
  catalogue,
  dueOptional = false,
  percentOnly = false,
  note,
  issued,
  issueLabel,
  cancelTo,
  onSave,
}: {
  path: DocumentPath;
  form: EditorForm;
  words: EditorWords;
  /** The field that chooses who it is for. */
  party: ReactNode;
  currencies: readonly string[];
  currencyHint?: string | undefined;
  currencyLocked?: boolean;
  onCurrency?: (currency: string) => void;
  onDate?: (date: string) => void;
  /** Offers a rate of its own; the hint says what is used without one. */
  exchangeRate?: { hint: string } | undefined;
  /** The rate of a saved document that has VAT on the whole of it. */
  vatRate?: string | null;
  startTax: TaxType;
  catalogue: boolean;
  dueOptional?: boolean;
  /** A discount is always a percentage. */
  percentOnly?: boolean;
  /** Above the form, such as what changing a sent invoice means. */
  note?: ReactNode;
  /** It was sent already, so there is only one way to save it. */
  issued: boolean;
  /** "Save and mark as sent". */
  issueLabel: string;
  cancelTo: string;
  /** `issue` when it should also be marked as sent. */
  onSave: (values: DocumentValues, issue: boolean) => Promise<void>;
}) {
  const { control } = form;
  const { errors, isSubmitting } = useFormState({ control });
  const currency = useWatch({ control, name: "currency" });
  const live = useDocumentTotals(path, control, vatRate);

  return (
    <form
      noValidate
      onSubmit={(event) => {
        const button = (event.nativeEvent as SubmitEvent).submitter;
        const issue =
          button instanceof HTMLButtonElement && button.value === "issue";
        void submitWith(
          form,
          (values) => onSave(values, issue),
          documentField
        )(event);
      }}
      className="flex flex-col gap-4"
    >
      {note && (
        <p className="flex items-start gap-2 rounded-button bg-info-bg px-3 py-2.5 text-sm text-info">
          <Info size={14} aria-hidden className="mt-0.5 shrink-0" />
          <span>{note}</span>
        </p>
      )}
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <Card title={words.party}>{party}</Card>
          <Card title="Details">
            <FieldGrid>
              <FormField form={form} name="date" label={words.date} required>
                {({ onChange, ...field }) => (
                  <Input
                    {...field}
                    type="date"
                    onChange={(event) => {
                      void onChange(event);
                      onDate?.(event.target.value);
                    }}
                  />
                )}
              </FormField>
              <FormField
                form={form}
                name="dueDate"
                label={words.dueDate}
                required={!dueOptional}
              >
                {(field) => <Input {...field} type="date" />}
              </FormField>
              <FormField
                form={form}
                name="currency"
                label="Currency"
                hint={currencyHint}
                required
              >
                {({ onChange, ...field }) => (
                  <Select
                    {...field}
                    disabled={currencyLocked}
                    onChange={(event) => {
                      void onChange(event);
                      onCurrency?.(event.target.value);
                    }}
                  >
                    <Options
                      options={currencies.map((code) => ({
                        value: code,
                        label: code,
                      }))}
                    />
                  </Select>
                )}
              </FormField>
              <FormField form={form} name="reference" label={words.reference}>
                {(field) => <Input {...field} autoComplete="off" />}
              </FormField>
              {exchangeRate && (
                <FormField
                  form={form}
                  name="exchangeRate"
                  label={`Shillings for 1 ${currency}`}
                  hint={exchangeRate.hint}
                >
                  {(field) => (
                    <Input {...field} inputMode="decimal" className="figures" />
                  )}
                </FormField>
              )}
            </FieldGrid>
          </Card>
          <Card title="Items">
            {vatRate && (
              <div className="mb-4">
                <Checkbox
                  {...form.register("documentVat")}
                  label={`VAT of ${plainDecimal(toPercent(vatRate))}% on the whole document`}
                  hint="This document was made this way. Untick it to set the tax of each line."
                />
              </div>
            )}
            <LineItems
              form={form}
              currency={currency}
              catalogue={catalogue}
              startTax={startTax}
              lineTotal={live.lineTotal}
            />
          </Card>
          <Card
            title="Notes and terms"
            description="Both are printed on the document."
          >
            <FieldGrid>
              <FormField form={form} name="notes" label="Notes">
                {(field) => <Textarea {...field} rows={4} />}
              </FormField>
              <FormField form={form} name="terms" label="Terms and conditions">
                {(field) => <Textarea {...field} rows={4} />}
              </FormField>
            </FieldGrid>
          </Card>
        </div>
        <Card title="Totals" className="lg:sticky lg:top-18">
          <div className="flex flex-col gap-4">
            <div className="grid grid-cols-2 items-start gap-3">
              <FormField
                form={form}
                name="discount"
                label={percentOnly ? "Discount (%)" : "Discount"}
                {...(percentOnly && { className: "col-span-2" })}
              >
                {(field) => (
                  <Input
                    {...field}
                    inputMode="decimal"
                    className="figures text-end"
                  />
                )}
              </FormField>
              {!percentOnly && (
                <FormField form={form} name="discountType" label="Discount in">
                  {(field) => (
                    <Select {...field}>
                      <option value="percentage">Percent</option>
                      <option value="amount">{currency}</option>
                    </Select>
                  )}
                </FormField>
              )}
            </div>
            <div aria-live="polite">
              {live.error ? (
                <p className="text-sm text-bad">{errorMessage(live.error)}</p>
              ) : live.totals ? (
                <TotalsBlock
                  currency={currency}
                  totals={live.totals}
                  stale={live.stale}
                />
              ) : (
                <p className="text-sm text-muted">
                  The total shows here once a line has a quantity and a price.
                </p>
              )}
            </div>
          </div>
        </Card>
      </div>
      <div className="sticky bottom-3 z-10 flex flex-col gap-3 rounded-card bg-surface px-5 py-3.5 shadow-float ring-1 ring-line-2">
        <FormError message={errors.root?.message} />
        <div className="flex flex-wrap justify-end gap-2 max-sm:*:grow">
          <ButtonLink to={cancelTo}>Cancel</ButtonLink>
          {issued ? (
            <Button type="submit" variant="primary" pending={isSubmitting}>
              Save changes
            </Button>
          ) : (
            <>
              <Button type="submit" pending={isSubmitting}>
                Save as draft
              </Button>
              <Button
                type="submit"
                value="issue"
                variant="primary"
                pending={isSubmitting}
              >
                {issueLabel}
              </Button>
            </>
          )}
        </div>
      </div>
    </form>
  );
}
