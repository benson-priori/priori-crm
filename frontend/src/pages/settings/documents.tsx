/**
 * Settings › Documents — what new invoices, quotes, expenses and purchase
 * orders start with (the Documents settings section; a manager or admin may
 * change it).
 *
 * - Due dates: the days each new document starts with.
 * - Numbering: the prefix of each document's reference. The number carries
 *   on across a change (IN-0101 is followed by INV-0102).
 * - Terms: printed on new documents; anyone creating one can change them.
 * - Email text: replaces the closing line of the email that sends each type.
 * - Tax reference: the country whose label documents print for the tax PIN.
 *
 * Everything applies to new documents only; documents already created keep
 * what they have.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm, useWatch, type Control, type UseFormRegister } from "react-hook-form";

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
import { COUNTRIES } from "@/lib/countries";
import { useUnsavedChanges } from "@/lib/unsaved-changes";
import type { DocumentSettings } from "@/services/settingsApi";
import {
  documentsSchema,
  MAX_DEFAULT_SEND_MESSAGE_LENGTH,
  MAX_DEFAULT_TERMS_LENGTH,
  type DocumentsFormData,
} from "@/validations/settingsSchema";

const textareaClass =
  "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm outline-none focus:border-priori-purple resize-y disabled:bg-gray-50 disabled:text-gray-500";

const DAY_FIELDS = [
  { name: "invoiceDueDays", label: "Invoices are due after", hint: "From the invoice date." },
  { name: "quoteValidDays", label: "Quotes are valid for", hint: "From the quote date." },
  { name: "expenseDueDays", label: "Expenses are due after", hint: "From the expense date." },
] as const;

const PREFIX_FIELDS = [
  { name: "invoicePrefix", label: "Invoices", digits: 4 },
  { name: "quotePrefix", label: "Quotes", digits: 4 },
  { name: "expensePrefix", label: "Expenses", digits: 4 },
  { name: "purchaseOrderPrefix", label: "Purchase orders", digits: 6 },
] as const;

const TYPES = [
  { key: "invoice", label: "Invoices" },
  { key: "quote", label: "Quotes" },
  { key: "purchaseOrder", label: "Purchase orders" },
] as const;

type TextField =
  | "invoiceTerms"
  | "quoteTerms"
  | "purchaseOrderTerms"
  | "invoiceMessage"
  | "quoteMessage"
  | "purchaseOrderMessage";

const FIELDS = [
  ...DAY_FIELDS.map((f) => f.name),
  ...PREFIX_FIELDS.map((f) => f.name),
  "invoiceTerms",
  "quoteTerms",
  "purchaseOrderTerms",
  "invoiceMessage",
  "quoteMessage",
  "purchaseOrderMessage",
  "jurisdiction",
] as const;

function toForm(value: DocumentSettings): DocumentsFormData {
  return {
    ...value,
    invoiceTerms: value.invoiceTerms ?? "",
    quoteTerms: value.quoteTerms ?? "",
    purchaseOrderTerms: value.purchaseOrderTerms ?? "",
    invoiceMessage: value.invoiceMessage ?? "",
    quoteMessage: value.quoteMessage ?? "",
    purchaseOrderMessage: value.purchaseOrderMessage ?? "",
  };
}

function fromForm(data: DocumentsFormData): Partial<DocumentSettings> {
  const orNull = (text: string) => (text.trim() ? text : null);
  return {
    ...data,
    invoiceTerms: orNull(data.invoiceTerms),
    quoteTerms: orNull(data.quoteTerms),
    purchaseOrderTerms: orNull(data.purchaseOrderTerms),
    invoiceMessage: orNull(data.invoiceMessage),
    quoteMessage: orNull(data.quoteMessage),
    purchaseOrderMessage: orNull(data.purchaseOrderMessage),
  };
}

export default function DocumentSettingsPage() {
  const { section, loading, loadError, save } = useSettingsSection("documents");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const seeded = useRef(false);

  const {
    control,
    register,
    handleSubmit,
    reset,
    setError: setFieldError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<DocumentsFormData>({ resolver: zodResolver(documentsSchema) });
  useUnsavedChanges(isDirty);

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset(toForm(section.value));
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading document settings..." />;
  if (!section) {
    return <p className="text-sm text-red-700">{loadError ?? "Document settings could not be loaded."}</p>;
  }
  const canEdit = section.canEdit;

  const onSubmit = async (data: DocumentsFormData) => {
    setError(null);
    try {
      const next = await save(fromForm(data), note);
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
        title="Due dates"
        description="New documents start with these dates, and anyone creating one can change them."
      >
        <div className="grid gap-5 md:grid-cols-3">
          {DAY_FIELDS.map((field) => (
            <FieldLabel key={field.name} label={field.label} hint={field.hint}>
              <Input
                {...register(field.name, { valueAsNumber: true })}
                type="number"
                min={0}
                max={365}
                step={1}
                suffix="days"
                disabled={!canEdit}
                error={errors[field.name]?.message}
              />
            </FieldLabel>
          ))}
        </div>
      </SettingsSection>

      <SettingsSection
        title="Numbering"
        description="The start of each new document's reference. Numbers carry on when you change a prefix, so no reference is ever issued twice."
      >
        <div className="grid gap-5 md:grid-cols-4">
          {PREFIX_FIELDS.map((field) => (
            <PrefixField
              key={field.name}
              control={control}
              register={register}
              name={field.name}
              label={field.label}
              digits={field.digits}
              disabled={!canEdit}
              error={errors[field.name]?.message}
            />
          ))}
        </div>
      </SettingsSection>

      <SettingsSection
        title="Terms"
        description="Printed on new documents; anyone creating one can change them there."
      >
        {TYPES.map((type) => (
          <TextArea
            key={type.key}
            control={control}
            register={register}
            name={`${type.key}Terms` as TextField}
            label={type.label}
            max={MAX_DEFAULT_TERMS_LENGTH}
            rows={4}
            placeholder={type.key === "purchaseOrder" ? undefined : "None: new documents start blank"}
            disabled={!canEdit}
            error={errors[`${type.key}Terms` as TextField]?.message}
          />
        ))}
      </SettingsSection>

      <SettingsSection
        title="Email text"
        description="Replaces the closing line of the email that sends each document. The greeting, the reference, the amount and your sign-off stay."
      >
        {TYPES.map((type) => (
          <TextArea
            key={type.key}
            control={control}
            register={register}
            name={`${type.key}Message` as TextField}
            label={type.label}
            max={MAX_DEFAULT_SEND_MESSAGE_LENGTH}
            rows={3}
            placeholder="None: the standard closing line"
            disabled={!canEdit}
            error={errors[`${type.key}Message` as TextField]?.message}
          />
        ))}
      </SettingsSection>

      <SettingsSection title="Tax reference">
        <FieldLabel
          label="Country"
          hint="Decides the label printed beside your tax number, such as KRA PIN in Kenya."
        >
          <Controller
            name="jurisdiction"
            control={control}
            render={({ field }) => (
              <Select
                {...field}
                id="jurisdiction"
                onChange={(event) => {
                  field.onChange(event);
                  setSaved(false);
                }}
                options={COUNTRIES}
                placeholder="Select country"
                disabled={!canEdit}
                error={errors.jurisdiction?.message}
              />
            )}
          />
        </FieldLabel>
      </SettingsSection>

      {canEdit ? (
        <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
      ) : (
        <ReadOnlyNotice>Only an admin or a manager can change document settings.</ReadOnlyNotice>
      )}
    </form>
  );
}

function PrefixField({
  control,
  register,
  name,
  label,
  digits,
  disabled,
  error,
}: Readonly<{
  control: Control<DocumentsFormData>;
  register: UseFormRegister<DocumentsFormData>;
  name: (typeof PREFIX_FIELDS)[number]["name"];
  label: string;
  digits: number;
  disabled: boolean;
  error?: string;
}>) {
  const prefix = useWatch({ control, name }) ?? "";
  const example = `${(prefix || "").toUpperCase()}-${"1".padStart(digits, "0")}`;
  return (
    <FieldLabel label={label} hint={`As in ${example}`}>
      <Input
        {...register(name)}
        maxLength={8}
        autoCapitalize="characters"
        disabled={disabled}
        error={error}
      />
    </FieldLabel>
  );
}

function TextArea({
  control,
  register,
  name,
  label,
  max,
  rows,
  placeholder,
  disabled,
  error,
}: Readonly<{
  control: Control<DocumentsFormData>;
  register: UseFormRegister<DocumentsFormData>;
  name: TextField;
  label: string;
  max: number;
  rows: number;
  placeholder?: string;
  disabled: boolean;
  error?: string;
}>) {
  const text = useWatch({ control, name }) ?? "";
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-sm font-semibold text-gray-800">{label}</span>
      <textarea
        {...register(name)}
        rows={rows}
        maxLength={max}
        placeholder={placeholder}
        disabled={disabled}
        className={textareaClass}
      />
      <span className="flex justify-between text-xs">
        <span className="text-red-500">{error}</span>
        <span className="text-gray-400">
          {text.length}/{max}
        </span>
      </span>
    </label>
  );
}
