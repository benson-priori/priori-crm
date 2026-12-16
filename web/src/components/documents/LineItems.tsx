import { Plus, Trash2 } from "lucide-react";
import { useController, useFieldArray, useWatch } from "react-hook-form";

import type { EditorForm } from "@/components/documents/editor-form";
import { Button, IconButton } from "@/components/ui/Button";
import { Suggest } from "@/components/ui/Combobox";
import { Field } from "@/components/ui/Field";
import { Money } from "@/components/ui/Figures";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { newLine } from "@/lib/documents/form";
import { taxOptions, type TaxType } from "@/lib/documents/tax";
import { searchProducts } from "@/services/products";

interface LineProps {
  form: EditorForm;
  currency: string;
  /** Suggest products of the catalogue, with their prices. */
  catalogue: boolean;
  lineTotal: (place: number) => number | undefined;
}

/** The lines of a document being written. */
export function LineItems({
  startTax,
  ...props
}: LineProps & {
  /** The tax a new line starts with. */
  startTax: TaxType;
}) {
  const { form } = props;
  const { fields, append, remove } = useFieldArray({
    control: form.control,
    name: "lines",
  });
  const error = form.formState.errors.lines;

  const removeLine = (place: number) => {
    remove(place);
    // Focus would be lost with the button that was pressed.
    const next = Math.min(place, fields.length - 2);
    requestAnimationFrame(() => form.setFocus(`lines.${next}.itemName`));
  };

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
              onRemove={fields.length > 1 ? () => removeLine(place) : undefined}
            />
          </li>
        ))}
      </ol>
      {(error?.root?.message ?? error?.message) ? (
        <p role="alert" className="text-xs text-bad">
          {error?.root?.message ?? error?.message}
        </p>
      ) : null}
      <Button
        icon={Plus}
        className="self-start"
        onClick={() =>
          append(newLine(startTax), {
            focusName: `lines.${fields.length}.itemName`,
          })
        }
      >
        Add line
      </Button>
    </div>
  );
}

function Line({
  form,
  currency,
  catalogue,
  lineTotal,
  place,
  onRemove,
}: LineProps & { place: number; onRemove: (() => void) | undefined }) {
  const at = `lines.${place}` as const;
  const { field, fieldState } = useController({
    control: form.control,
    name: `${at}.itemName`,
  });
  const [date, documentVat, taxType] = useWatch({
    control: form.control,
    name: ["date", "documentVat", `${at}.taxType`],
  });
  const total = lineTotal(place);
  const set = (
    name: "productId" | "description" | "unitPrice",
    value: string
  ) =>
    form.setValue(`${at}.${name}`, value, {
      shouldDirty: true,
      shouldValidate: form.formState.isSubmitted,
    });

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start gap-2">
        <div className="grid min-w-0 grow items-start gap-3 sm:grid-cols-2">
          <Field label="Item" error={fieldState.error?.message} required>
            {(control) =>
              catalogue ? (
                <Suggest
                  control={control}
                  inputRef={field.ref}
                  text={field.value}
                  onText={(text) => {
                    field.onChange(text);
                    // It is no longer what the catalogue calls it.
                    set("productId", "");
                  }}
                  onBlur={field.onBlur}
                  source={`products/${currency}`}
                  load={(search, signal) =>
                    searchProducts(search, currency, signal)
                  }
                  onPick={(product) => {
                    field.onChange(product.label);
                    set("productId", product.id);
                    if (product.price) set("unitPrice", product.price);
                    if (product.description)
                      set("description", product.description);
                  }}
                />
              ) : (
                <Input {...control} {...field} autoComplete="off" />
              )
            }
          </Field>
          <FormField form={form} name={`${at}.description`} label="Description">
            {(control) => <Textarea {...control} rows={1} />}
          </FormField>
        </div>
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
          label="Quantity"
          required
        >
          {(control) => (
            <Input
              {...control}
              inputMode="decimal"
              className="figures text-end"
            />
          )}
        </FormField>
        <FormField
          form={form}
          name={`${at}.unitPrice`}
          label={`Price (${currency})`}
          required
        >
          {(control) => (
            <Input
              {...control}
              inputMode="decimal"
              className="figures text-end"
            />
          )}
        </FormField>
        <FormField form={form} name={`${at}.taxType`} label="Tax">
          {(control) => (
            <Select {...control} disabled={documentVat}>
              <Options options={taxOptions(date, taxType)} />
            </Select>
          )}
        </FormField>
        <div className="flex min-w-0 flex-col gap-1.5 text-end">
          <span className="text-sm font-medium text-head">Amount</span>
          <output className="flex h-9.5 items-center justify-end text-head">
            {total === undefined ? (
              "—"
            ) : (
              <Money amount={total} currency={currency} />
            )}
          </output>
        </div>
      </div>
    </div>
  );
}
