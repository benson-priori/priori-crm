import { Trash2 } from "lucide-react";
import { useWatch, type UseFormReturn } from "react-hook-form";
import { Link } from "react-router-dom";

import { BillingFields } from "@/components/settings/BillingFields";
import { IconButton } from "@/components/ui/Button";
import { FormField } from "@/components/ui/FormField";
import { Checkbox, Input } from "@/components/ui/Inputs";
import { currencyName } from "@/lib/currencies";
import {
  isBuiltInCurrency,
  type CurrenciesInput,
} from "@/lib/settings/currency-form";
import { SETTINGS_PAGES } from "@/lib/settings/pages";

/** One currency: on or off, its rate, and what new customers billed in it start with. */
export function CurrencyRow<Output>({
  form,
  index,
  code,
  dollarRate,
  onRemove,
}: {
  form: UseFormReturn<CurrenciesInput, unknown, Output>;
  index: number;
  code: string;
  dollarRate: string;
  onRemove: (() => void) | undefined;
}) {
  const at = `currencies.${index}` as const;
  const ownBilling = useWatch({
    control: form.control,
    name: `${at}.ownBilling`,
  });
  const name = currencyName(code);
  const builtIn = isBuiltInCurrency(code);

  return (
    <li className="flex flex-col gap-3 py-4 first:pt-1">
      <div className="grid items-start gap-x-4 gap-y-3 sm:grid-cols-[minmax(0,1fr)_240px_2.25rem]">
        <div>
          <p className="font-medium text-head">
            {code} <span className="font-normal text-muted">{name}</span>
          </p>
          <div className="mt-1.5">
            {code === "KES" ? (
              <p className="text-xs text-muted">
                Always on: VAT is declared in shillings.
              </p>
            ) : (
              <Checkbox
                label="On"
                aria-label={`${name} is on`}
                {...form.register(`${at}.enabled`)}
              />
            )}
          </div>
        </div>
        {builtIn ? (
          code === "USD" && (
            <p className="text-sm text-muted sm:col-span-2">
              1 USD is KES {dollarRate}. Change it in{" "}
              <Link
                to={SETTINGS_PAGES.money.path}
                className="text-accent underline underline-offset-2"
              >
                Money and tax
              </Link>
              .
            </p>
          )
        ) : (
          <>
            <FormField
              form={form}
              name={`${at}.kesRate`}
              label={`Kenyan shillings for one ${code}`}
              required
            >
              {(control) => (
                <Input {...control} inputMode="decimal" className="figures" />
              )}
            </FormField>
            {onRemove && (
              <IconButton
                icon={Trash2}
                label={`Remove ${code}`}
                onClick={onRemove}
                className="sm:mt-6"
              />
            )}
          </>
        )}
      </div>
      {!builtIn && (
        <>
          <Checkbox
            label={`New customers billed in ${code} start with their own terms`}
            hint="Otherwise they start with the dollar terms and tax, and the dollar credit limit converted."
            {...form.register(`${at}.ownBilling`)}
          />
          {ownBilling && (
            <BillingFields form={form} name={`${at}.billing`} currency={code} />
          )}
        </>
      )}
    </li>
  );
}
