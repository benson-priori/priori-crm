import type { FieldValues, Path, UseFormReturn } from "react-hook-form";

import { ApiError, errorMessage, isCancelled } from "./errors.ts";

/**
 * Move to the first field with an error. The form library skips a field it
 * has no input for, such as the customer, and that one can be out of sight.
 */
function showFirstError(form: EventTarget | null | undefined) {
  if (typeof HTMLFormElement === "undefined") return;
  if (!(form instanceof HTMLFormElement)) return;
  // Once the errors are on the screen and the library has moved.
  setTimeout(() =>
    requestAnimationFrame(() => {
      const field = form.querySelector<HTMLElement>("[aria-invalid=true]");
      field?.focus({ preventScroll: true });
      // In the middle, clear of the bars at the top and the bottom.
      field?.scrollIntoView({ block: "center" });
    })
  );
}

/**
 * Submit a react-hook-form form and put what the API refused where it
 * belongs: beside a field the form has, otherwise above the buttons
 * (`errors.root`, shown by FormError).
 *
 * The API names a field by its path, such as "taxPin" or "items.0.price".
 * `rename` gives the form's name for the ones it calls something else.
 */
export function submitWith<Input extends FieldValues, Output>(
  form: UseFormReturn<Input, unknown, Output>,
  save: (values: Output) => Promise<void>,
  rename: (field: string) => string = (field) => field
) {
  return form.handleSubmit(
    async (values) => {
      try {
        await save(values);
      } catch (error) {
        if (isCancelled(error)) return;
        const refused = Object.entries(
          error instanceof ApiError ? error.fieldErrors : {}
        );
        const known = form.getValues();
        let placed = 0;
        for (const [field, message] of refused) {
          const name = rename(field);
          if (!Object.hasOwn(known, name.split(".")[0] ?? "")) continue;
          form.setError(
            name as Path<Input>,
            { message },
            { shouldFocus: placed === 0 }
          );
          placed += 1;
        }
        if (placed === 0 || placed < refused.length) {
          form.setError("root", { message: errorMessage(error) });
        }
      }
    },
    (_, event) => showFirstError(event?.target as EventTarget | undefined)
  );
}

/** "line_items[0].unit_price" is "lineItems.0.unitPrice": the API uses both. */
export const camelPath = (path: string): string =>
  path
    .replace(/\[(\d+)\]/g, ".$1")
    .replace(/_([a-z0-9])/g, (_, letter: string) => letter.toUpperCase());
