import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid, Fieldset } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Options, Select, Textarea } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { camelPath, submitWith } from "@/lib/forms";
import {
  LIST_CURRENCY,
  PRODUCT_KINDS,
  productSchema,
  productToForm,
  toProduct,
} from "@/lib/sales-desk/product-form";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { createProduct, updateProduct, type Product } from "@/services/products";

/** Adds a product with its prices, or changes one. */
export function ProductDialog({
  product,
  categories,
  onClose,
  onSaved,
}: {
  /** The product to change. A new one when left out. */
  product?: Product | undefined;
  /** Suggested while typing. */
  categories: readonly string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { context } = useOrganisation();
  const toast = useToast();
  const defaults = productToForm(product, context.currencies);
  const form = useForm({
    resolver: zodResolver(productSchema),
    defaultValues: defaults,
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(
    form,
    async (values) => {
      if (product) await updateProduct(product, toProduct(values));
      else await createProduct(toProduct(values));
      toast.success(
        product ? "Your changes are saved." : `${values.name} is added.`
      );
      onSaved();
    },
    camelPath
  );
  const others = Object.keys(defaults.prices);

  return (
    <Dialog
      title={product ? `Edit ${product.name}` : "Add product"}
      wide
      onClose={onClose}
      busy={isSubmitting}
      onSubmit={(event) => void submit(event)}
      footer={
        <DialogActions
          confirmLabel={product ? "Save changes" : "Add product"}
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <FormField form={form} name="name" label="Name" required>
        {(control) => <Input {...control} autoComplete="off" />}
      </FormField>
      <FieldGrid>
        <FormField form={form} name="category" label="Category">
          {(control) => (
            <>
              <Input
                {...control}
                list="product-categories"
                autoComplete="off"
                placeholder="Other"
              />
              <datalist id="product-categories">
                {categories.map((value) => (
                  <option key={value} value={value} />
                ))}
              </datalist>
            </>
          )}
        </FormField>
        <FormField form={form} name="kind" label="Charged">
          {(control) => (
            <Select {...control}>
              <Options options={PRODUCT_KINDS} />
            </Select>
          )}
        </FormField>
        <FormField
          form={form}
          name="usdPrice"
          label={`Price (${LIST_CURRENCY})`}
          required
        >
          {(control) => (
            <Input {...control} inputMode="decimal" className="figures" />
          )}
        </FormField>
      </FieldGrid>
      {others.length > 0 && (
        <Fieldset legend="Fixed prices">
          <p className="-mt-1.5 text-xs text-muted">
            Leave one empty to convert the {LIST_CURRENCY} price at the rate in
            Settings.
          </p>
          <FieldGrid>
            {others.map((code) => (
              <FormField
                key={code}
                form={form}
                name={`prices.${code}`}
                label={`Price (${code})`}
              >
                {(control) => (
                  <Input
                    {...control}
                    inputMode="decimal"
                    placeholder="Converted"
                    className="figures"
                  />
                )}
              </FormField>
            ))}
          </FieldGrid>
        </Fieldset>
      )}
      <FormField form={form} name="description" label="Description">
        {(control) => <Textarea {...control} rows={2} />}
      </FormField>
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
