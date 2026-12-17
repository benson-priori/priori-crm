import { Plus, Trash2 } from "lucide-react";
import {
  useController,
  useFieldArray,
  useWatch,
  type UseFormReturn,
} from "react-hook-form";

import { Button, IconButton } from "@/components/ui/Button";
import { Picker } from "@/components/ui/Combobox";
import { Field } from "@/components/ui/Field";
import { Money } from "@/components/ui/Figures";
import { FormField } from "@/components/ui/FormField";
import { Input, Select } from "@/components/ui/Inputs";
import {
  newSalesLine,
  type SalesQuoteForm,
  type SalesQuoteValues,
} from "@/lib/sales-desk/quote-form";
import type { Schema } from "@/lib/schema";
import { searchProducts } from "@/services/products";

export type SalesQuoteFormState = UseFormReturn<
  SalesQuoteForm,
  unknown,
  SalesQuoteValues
>;

interface LineProps {
  form: SalesQuoteFormState;
  currency: string;
  /** What paying yearly takes off, in percent, such as "10". */
  annualDiscount: string | undefined;
  /** What the API made of a line, when it could. */
  priced: (place: number) => Schema<"SalesQuoteLineResponse"> | undefined;
}

/** The products of a quote being written. */
export function SalesQuoteLines(props: LineProps) {
  const { form } = props;
  const { fields, append, remove } = useFieldArray({
    control: form.control,
    name: "lines",
  });
  const error = form.formState.errors.lines;
  const message = error?.root?.message ?? error?.message;
  return (
    <div className="flex flex-col gap-3">
      <ol className="flex flex-col gap-3">
        {fields.map((field, place) => (
          <li
            key={field.id}
            aria-label={`Line ${place + 1}`}
            className="rounded-panel border border-line bg-row p-3.5"
          >
            <Line
              {...props}
              place={place}
              onRemove={fields.length > 1 ? () => remove(place) : undefined}
            />
          </li>
        ))}
      </ol>
      {message && (
        <p role="alert" className="text-xs text-bad">
          {message}
        </p>
      )}
      <Button
        icon={Plus}
        className="self-start"
        onClick={() =>
          append(newSalesLine(), {
            focusName: `lines.${fields.length}.productId`,
          })
        }
      >
        Add product
      </Button>
    </div>
  );
}

function Line({
  form,
  currency,
  annualDiscount,
  priced,
  place,
  onRemove,
}: LineProps & { place: number; onRemove: (() => void) | undefined }) {
  const at = `lines.${place}` as const;
  const { field, fieldState } = useController({
    control: form.control,
    name: `${at}.productId`,
  });
  const [name, kind, billing] = useWatch({
    control: form.control,
    name: [`${at}.productName`, `${at}.kind`, `${at}.billing`],
  });
  const price = priced(place);
  const service = kind === "service";

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start gap-2">
        <Field
          label="Product"
          required
          error={fieldState.error?.message}
          className="grow"
        >
          {(control) => (
            <Picker
              control={{ ...control, placeholder: "Search the catalogue" }}
              inputRef={field.ref}
              selected={
                field.value ? { id: field.value, label: name } : undefined
              }
              onBlur={field.onBlur}
              source={`products/${currency}`}
              load={(search, signal) =>
                searchProducts(search, currency, signal)
              }
              none="No active product matches."
              onSelect={(product) => {
                field.onChange(product.id);
                form.setValue(`${at}.productName`, product.label);
                form.setValue(`${at}.kind`, product.kind);
                form.setValue(
                  `${at}.billing`,
                  product.kind === "service" ? "once" : "annual"
                );
              }}
            />
          )}
        </Field>
        {onRemove && (
          <IconButton
            icon={Trash2}
            label={`Remove line ${place + 1}`}
            size="sm"
            onClick={onRemove}
          />
        )}
      </div>
      <div className="grid grid-cols-2 items-start gap-3 sm:grid-cols-4">
        <FormField
          form={form}
          name={`${at}.quantity`}
          label={service ? "Quantity" : "Users"}
          required
        >
          {(control) => (
            <Input
              {...control}
              inputMode="numeric"
              className="figures text-end"
            />
          )}
        </FormField>
        <FormField form={form} name={`${at}.billing`}
          label="Billed"
          hint={
            billing === "annual" && annualDiscount && `${annualDiscount}% off`
          }
        >
          {(control) => (
            <Select {...control} disabled={service}>
              {service ? (
                <option value="once">Once</option>
              ) : (
                <>
                  <option value="annual">Yearly</option>
                  <option value="monthly">Monthly</option>
                </>
              )}
            </Select>
          )}
        </FormField>
        <FormField
          form={form}
          name={`${at}.discount`}
          label="Extra discount (%)"
        >
          {(control) => (
            <Input
              {...control}
              inputMode="decimal"
              placeholder="0"
              className="figures text-end"
            />
          )}
        </FormField>
        <div className="flex min-w-0 flex-col gap-1.5 text-end">
          <span className="text-sm font-medium text-head">
            {service ? "Amount" : "For a year"}
          </span>
          <output className="text-head">
            {price ? (
              <>
                <Money amount={price.line_total} currency={currency} />
                <span className="block text-xs text-muted">
                  <Money amount={price.unit_price} currency={currency} />{" "}
                  {service ? "each" : "a user, a month"}
                </span>
              </>
            ) : (
              "—"
            )}
          </output>
        </div>
      </div>
    </div>
  );
}
