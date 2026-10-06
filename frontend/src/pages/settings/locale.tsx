/**
 * Settings › Locale and formats — language, time zone, and how dates and
 * amounts are written.
 *
 * The time zone decides the organisation's "today" (overdue items, reports,
 * scheduled jobs). Date style and currency display apply on screen, on PDFs
 * and in Excel exports; "As today" keeps each surface's current format.
 * The two switches decide whether members may set their own locale or time
 * zone for their screen (My preferences).
 *
 * The clock and the first day of the week apply on screen. The financial
 * year decides what "This quarter" and "This year" mean in reports,
 * statements and the dashboard, and the Sales Desk's quarterly targets.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";

import {
  FieldLabel,
  ReadOnlyNotice,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { LoadingState } from "@/components/ui/LoadingState";
import { Select } from "@/components/ui/Select";
import { Toggle } from "@/components/ui/Toggle";
import { applyFieldErrors, useSettingsSection } from "@/hooks/useSettingsSection";
import { useUnsavedChanges } from "@/lib/unsaved-changes";
import {
  CURRENCY_DISPLAY_OPTIONS,
  DATE_STYLE_OPTIONS,
  LOCALE_OPTIONS,
  timeZoneOptions,
} from "@/lib/locale-options";
import { localeSchema, type LocaleFormData } from "@/validations/settingsSchema";

const FIELDS = [
  "locale",
  "timeZone",
  "dateStyle",
  "currencyDisplay",
  "allowLocaleOverride",
  "allowTimeZoneOverride",
  "clock",
  "firstDayOfWeek",
  "fiscalYearStartMonth",
] as const;

const CLOCK_OPTIONS = [
  { value: "locale", label: "As the locale writes it", example: "Follows the language above" },
  { value: "12h", label: "12-hour", example: "2:05 pm" },
  { value: "24h", label: "24-hour", example: "14:05" },
] as const;

const WEEK_START_OPTIONS = [
  { value: "sunday", label: "Sunday" },
  { value: "monday", label: "Monday" },
  { value: "saturday", label: "Saturday" },
];

const MONTH_OPTIONS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
].map((label, index) => ({ value: String(index + 1), label }));

export default function LocaleSettingsPage() {
  const { section, loading, loadError, save } = useSettingsSection("locale");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const seeded = useRef(false);

  const {
    handleSubmit,
    reset,
    control,
    setError: setFieldError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<LocaleFormData>({
    resolver: zodResolver(localeSchema),
    defaultValues: {
      locale: "en-KE",
      timeZone: "Africa/Nairobi",
      dateStyle: "default",
      currencyDisplay: "default",
      allowLocaleOverride: true,
      allowTimeZoneOverride: false,
      clock: "locale",
      firstDayOfWeek: "sunday",
      fiscalYearStartMonth: 1,
    },
  });
  useUnsavedChanges(isDirty);

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset(section.value);
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading locale and formats..." />;
  if (!section) {
    return (
      <p className="text-sm text-red-700">{loadError ?? "Locale and formats could not be loaded."}</p>
    );
  }
  const canEdit = section.canEdit;
  const localeOptions = LOCALE_OPTIONS.some((o) => o.value === section.value.locale)
    ? LOCALE_OPTIONS
    : [{ value: section.value.locale, label: section.value.locale }, ...LOCALE_OPTIONS];

  const onSubmit = async (data: LocaleFormData) => {
    setError(null);
    try {
      const next = await save(data, note);
      reset(next.value);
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
        title="Language and time"
        description="Used by everyone in your organisation unless they may choose their own."
      >
        <FieldLabel label="Locale" hint="Decides separators and month names on screen.">
          <Controller
            control={control}
            name="locale"
            render={({ field }) => (
              <Select
                {...field}
                options={localeOptions}
                disabled={!canEdit}
                error={errors.locale?.message}
              />
            )}
          />
        </FieldLabel>
        <FieldLabel
          label="Time zone"
          hint={"Decides the organisation's “today”: overdue invoices, report periods and nightly jobs."}
        >
          <Controller
            control={control}
            name="timeZone"
            render={({ field }) => (
              <Select
                {...field}
                options={timeZoneOptions(section.value.timeZone)}
                searchable
                disabled={!canEdit}
                error={errors.timeZone?.message}
              />
            )}
          />
        </FieldLabel>
      </SettingsSection>

      <SettingsSection
        title="Dates and amounts"
        description="Applies on screen, on PDFs and in Excel exports. Issued documents keep the format they were issued with."
      >
        <Controller
          control={control}
          name="dateStyle"
          render={({ field }) => (
            <ChoiceGroup
              label="Date style"
              name="dateStyle"
              value={field.value}
              onChange={field.onChange}
              options={DATE_STYLE_OPTIONS}
              disabled={!canEdit}
            />
          )}
        />
        <Controller
          control={control}
          name="currencyDisplay"
          render={({ field }) => (
            <ChoiceGroup
              label="Currency labels"
              name="currencyDisplay"
              value={field.value}
              onChange={field.onChange}
              options={CURRENCY_DISPLAY_OPTIONS}
              disabled={!canEdit}
            />
          )}
        />
      </SettingsSection>

      <SettingsSection
        title="Calendar and clock"
        description="The clock applies to times on screen; members may choose their own under My preferences."
      >
        <Controller
          control={control}
          name="clock"
          render={({ field }) => (
            <ChoiceGroup
              label="Clock"
              name="clock"
              value={field.value}
              onChange={field.onChange}
              options={CLOCK_OPTIONS}
              disabled={!canEdit}
            />
          )}
        />
        <div className="grid gap-5 md:grid-cols-2">
          <FieldLabel label="Weeks start on" hint="The first column of every calendar.">
            <Controller
              control={control}
              name="firstDayOfWeek"
              render={({ field }) => (
                <Select
                  {...field}
                  options={WEEK_START_OPTIONS}
                  disabled={!canEdit}
                  error={errors.firstDayOfWeek?.message}
                />
              )}
            />
          </FieldLabel>
          <FieldLabel
            label="Financial year starts in"
            hint={"Decides “This quarter” and “This year” in reports and the Sales Desk's quarters."}
          >
            <Controller
              control={control}
              name="fiscalYearStartMonth"
              render={({ field }) => (
                <Select
                  {...field}
                  value={String(field.value)}
                  onChange={(event) => field.onChange(Number(event.target.value))}
                  options={MONTH_OPTIONS}
                  disabled={!canEdit}
                  error={errors.fiscalYearStartMonth?.message}
                />
              )}
            />
          </FieldLabel>
        </div>
      </SettingsSection>

      <SettingsSection
        title="Personal choices"
        description="Whether members may change these for their own screen under My preferences. Documents, exports and reports always use the organisation's settings."
      >
        <Controller
          control={control}
          name="allowLocaleOverride"
          render={({ field }) => (
            <Toggle
              checked={field.value}
              onChange={field.onChange}
              disabled={!canEdit}
              label="Members may choose their own locale"
            />
          )}
        />
        <Controller
          control={control}
          name="allowTimeZoneOverride"
          render={({ field }) => (
            <Toggle
              checked={field.value}
              onChange={field.onChange}
              disabled={!canEdit}
              label="Members may choose their own time zone for times on screen"
            />
          )}
        />
      </SettingsSection>

      {canEdit ? (
        <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
      ) : (
        <ReadOnlyNotice>Only an admin can change locale and formats.</ReadOnlyNotice>
      )}
    </form>
  );
}

function ChoiceGroup<V extends string>({
  label,
  name,
  value,
  onChange,
  options,
  disabled,
}: Readonly<{
  label: string;
  name: string;
  value: V;
  onChange: (value: V) => void;
  options: ReadonlyArray<{ value: V; label: string; example: string }>;
  disabled: boolean;
}>) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1.5 text-sm font-semibold text-gray-800">{label}</legend>
      {options.map((option) => (
        <label
          key={option.value}
          className="flex cursor-pointer items-start gap-3 rounded-lg border border-gray-200 px-3 py-2 has-[:checked]:border-priori-purple has-[:checked]:bg-purple-25/30"
        >
          <input
            type="radio"
            name={name}
            value={option.value}
            checked={value === option.value}
            onChange={() => onChange(option.value)}
            disabled={disabled}
            className="mt-1 accent-priori-purple"
          />
          <span className="flex flex-col">
            <span className="text-sm font-medium text-gray-900">{option.label}</span>
            <span className="text-xs text-gray-500">{option.example}</span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}
