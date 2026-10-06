/**
 * Settings › Money and tax — the exchange rate, the reporting currency, and
 * what new customers' billing profiles start with.
 *
 * The organisation works in US dollars and Kenyan shillings. The rate is
 * shillings per 1 US dollar; it gives the USD equivalents on lists and
 * dashboards and the quote builder's conversions row, and prices the
 * catalogue in shillings; no stored amount is ever converted. The reporting
 * currency is what statements, reports and the dashboard open in. Tax rates
 * follow the law and are not set here.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm, type Control, type FieldErrors } from "react-hook-form";

import {
  FieldLabel,
  ReadOnlyNotice,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/LoadingState";
import { Select } from "@/components/ui/Select";
import { applyFieldErrors, useSettingsSection } from "@/hooks/useSettingsSection";
import { useUnsavedChanges } from "@/lib/unsaved-changes";
import type { MoneySettings } from "@/services/settingsApi";
import { moneySchema, type MoneyFormData } from "@/validations/settingsSchema";

const FIELDS = [
  "kesPerUsd",
  "ratesAsOf",
  "reportingCurrency",
  "usdBilling.paymentTerms",
  "usdBilling.taxTreatment",
  "usdBilling.creditLimit",
  "kesBilling.paymentTerms",
  "kesBilling.taxTreatment",
  "kesBilling.creditLimit",
] as const;

const PAYMENT_TERMS_OPTIONS = ["On receipt", "14 days", "30 days", "45 days", "60 days"].map(
  (value) => ({ value, label: value })
);

// Labels as the Sales Desk drawers show them; the value is the API's.
const TAX_TREATMENT_OPTIONS = [
  { value: "VAT 16%", label: "VAT 16%" },
  { value: "Zero-rated (export)", label: "VAT 0% (zero-rated export)" },
  { value: "Exempt", label: "Exempt" },
];

const REPORTING_CURRENCY_OPTIONS = [
  { value: "KES", label: "Kenyan shillings (KES)" },
  { value: "USD", label: "US dollars (USD)" },
];

function toForm(value: MoneySettings): MoneyFormData {
  return { ...value, ratesAsOf: value.ratesAsOf ?? "" };
}

export default function MoneySettingsPage() {
  const { section, loading, loadError, save } = useSettingsSection("money");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const seeded = useRef(false);

  const {
    handleSubmit,
    reset,
    control,
    register,
    setError: setFieldError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<MoneyFormData>({ resolver: zodResolver(moneySchema) });
  useUnsavedChanges(isDirty);

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset(toForm(section.value));
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading money and tax..." />;
  if (!section) {
    return <p className="text-sm text-red-700">{loadError ?? "Money and tax could not be loaded."}</p>;
  }
  const canEdit = section.canEdit;

  const onSubmit = async (data: MoneyFormData) => {
    setError(null);
    try {
      const next = await save({ ...data, ratesAsOf: data.ratesAsOf || null }, note);
      reset(toForm(next.value));
      setNote("");
      setSaved(true);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, FIELDS));
    }
  };

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      onChange={() => setSaved(false)}
      noValidate
      className="max-w-3xl flex flex-col gap-8"
    >
      <SettingsSection
        title="Exchange rate"
        description="Used for USD equivalents, the quote builder's conversions and shilling prices. Amounts already saved are never converted."
      >
        <div className="grid gap-5 md:grid-cols-2">
          <FieldLabel label="Shillings per US dollar">
            <Input
              {...register("kesPerUsd")}
              inputMode="decimal"
              suffix="KES"
              disabled={!canEdit}
              error={errors.kesPerUsd?.message}
            />
          </FieldLabel>
          <FieldLabel label="Rate checked on" hint="Shown beside converted amounts.">
            <Input
              {...register("ratesAsOf")}
              type="date"
              disabled={!canEdit}
              error={errors.ratesAsOf?.message}
            />
          </FieldLabel>
        </div>
      </SettingsSection>

      <SettingsSection
        title="Reporting currency"
        description="Statements, reports and the dashboard open in this currency; anyone can switch while looking."
      >
        <div className="md:w-1/2">
          <FieldLabel label="Report in">
            <Controller
              control={control}
              name="reportingCurrency"
              render={({ field }) => (
                <Select
                  {...field}
                  options={REPORTING_CURRENCY_OPTIONS}
                  disabled={!canEdit}
                  error={errors.reportingCurrency?.message}
                />
              )}
            />
          </FieldLabel>
        </div>
      </SettingsSection>

      <SettingsSection
        title="New customers"
        description="Every customer gets a USD and a KES billing profile. New customers start with these values; existing profiles keep theirs."
      >
        <div className="grid gap-8 md:grid-cols-2">
          <BillingColumn
            currency="USD"
            prefix="usdBilling"
            control={control}
            errors={errors}
            disabled={!canEdit}
          />
          <BillingColumn
            currency="KES"
            prefix="kesBilling"
            control={control}
            errors={errors}
            disabled={!canEdit}
          />
        </div>
      </SettingsSection>

      <p className="text-sm text-gray-500">
        Tax rates, including the petroleum rates and their dates, follow Kenyan law and are not
        set here.
      </p>

      {canEdit ? (
        <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
      ) : (
        <ReadOnlyNotice>Only an admin or a manager can change money and tax.</ReadOnlyNotice>
      )}
    </form>
  );
}

function BillingColumn({
  currency,
  prefix,
  control,
  errors,
  disabled,
}: Readonly<{
  currency: "USD" | "KES";
  prefix: "usdBilling" | "kesBilling";
  control: Control<MoneyFormData>;
  errors: FieldErrors<MoneyFormData>;
  disabled: boolean;
}>) {
  const fieldErrors = errors[prefix];
  return (
    <div className="flex flex-col gap-4">
      <h3 className="text-sm font-semibold text-gray-900">{currency} profile</h3>
      <FieldLabel label="Payment terms">
        <Controller
          control={control}
          name={`${prefix}.paymentTerms`}
          render={({ field }) => (
            <Select
              {...field}
              options={PAYMENT_TERMS_OPTIONS}
              disabled={disabled}
              error={fieldErrors?.paymentTerms?.message}
            />
          )}
        />
      </FieldLabel>
      <FieldLabel label="Tax treatment">
        <Controller
          control={control}
          name={`${prefix}.taxTreatment`}
          render={({ field }) => (
            <Select
              {...field}
              options={TAX_TREATMENT_OPTIONS}
              disabled={disabled}
              error={fieldErrors?.taxTreatment?.message}
            />
          )}
        />
      </FieldLabel>
      <FieldLabel label="Credit limit">
        <Controller
          control={control}
          name={`${prefix}.creditLimit`}
          render={({ field }) => (
            <Input
              {...field}
              inputMode="decimal"
              suffix={currency}
              disabled={disabled}
              error={fieldErrors?.creditLimit?.message}
            />
          )}
        />
      </FieldLabel>
    </div>
  );
}
