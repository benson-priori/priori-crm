/**
 * My preferences — how the app looks and behaves for you.
 *
 * Preferences follow you into every organisation and change only your
 * screen: documents, exports and emails always use the organisation's
 * settings. Your organisation decides whether your own locale and time zone
 * apply; where it does not, the page shows its value instead.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";

import {
  FieldLabel,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { LoadingState } from "@/components/ui/LoadingState";
import { Select } from "@/components/ui/Select";
import { Toggle } from "@/components/ui/Toggle";
import { useOrganisation } from "@/hooks/organisation-context";
import { applyFieldErrors } from "@/hooks/useSettingsSection";
import {
  LANDING_PAGE_LABELS,
  LOCALE_OPTIONS,
  timeZoneOptions,
} from "@/lib/locale-options";
import {
  getPreferences,
  savePreferences,
  type PreferencesState,
  type UserPreferences,
} from "@/services/settingsApi";
import {
  preferencesSchema,
  type PreferencesFormData,
} from "@/validations/settingsSchema";

const TEXT_SIZES = [100, 110, 125, 150] as const;
const ROWS = [10, 20, 50, 100] as const;

const toForm = (value: UserPreferences): PreferencesFormData => ({
  ...value,
  locale: value.locale ?? "",
  timeZone: value.timeZone ?? "",
  defaultOrganisationId: value.defaultOrganisationId ?? "",
});

export default function PreferencesPage() {
  const { refresh } = useOrganisation();
  const [state, setState] = useState<PreferencesState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seeded = useRef(false);

  const {
    handleSubmit,
    reset,
    control,
    setError: setFieldError,
    formState: { errors, isSubmitting },
  } = useForm<PreferencesFormData>({
    resolver: zodResolver(preferencesSchema),
    defaultValues: {
      locale: "",
      timeZone: "",
      textSize: 100,
      reducedMotion: false,
      density: "comfortable",
      rowsPerPage: 10,
      landingPage: "/dashboard",
    },
  });

  useEffect(() => {
    getPreferences()
      .then((next) => {
        setState(next);
        if (!seeded.current) {
          seeded.current = true;
          reset(toForm(next.value));
        }
      })
      .catch((err) =>
        setLoadError(err instanceof Error ? err.message : "Your preferences could not be loaded.")
      );
  }, [reset]);

  if (!state) {
    return loadError ? (
      <p className="text-sm text-red-700">{loadError}</p>
    ) : (
      <LoadingState message="Loading your preferences..." />
    );
  }

  const onSubmit = async (data: PreferencesFormData) => {
    setError(null);
    try {
      const next = await savePreferences({
        ...data,
        locale: data.locale || null,
        timeZone: data.timeZone || null,
        defaultOrganisationId: data.defaultOrganisationId || null,
      });
      setState(next);
      reset(toForm(next.value));
      await refresh(); // apply to this screen at once
      setSaved(true);
    } catch (err) {
      setError(
        applyFieldErrors(err, setFieldError, [
          "locale",
          "timeZone",
          "textSize",
          "reducedMotion",
          "density",
          "rowsPerPage",
          "landingPage",
        ])
      );
    }
  };

  const orgLocale =
    LOCALE_OPTIONS.find((o) => o.value === state.organisation.locale)?.label ??
    state.organisation.locale;

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      onChange={() => setSaved(false)}
      noValidate
      className="max-w-3xl flex flex-col gap-8"
    >
      <SettingsSection
        title="Language and time"
        description="For your screen only. Documents and reports always use your organisation's settings."
      >
        <FieldLabel
          label="Locale"
          hint={
            state.locked.locale
              ? `Your organisation uses ${orgLocale} for everyone.`
              : "Decides separators and month names on your screen."
          }
        >
          <Controller
            control={control}
            name="locale"
            render={({ field }) => (
              <Select
                {...field}
                disabled={state.locked.locale}
                options={[
                { value: "", label: `Organisation default (${orgLocale})` },
                ...LOCALE_OPTIONS,
                ]}
                error={errors.locale?.message}
              />
            )}
          />
        </FieldLabel>
        <FieldLabel
          label="Time zone"
          hint={
            state.locked.timeZone
              ? `Your organisation uses ${state.organisation.timeZone} for everyone.`
              : "Used for times shown on your screen, such as the settings history."
          }
        >
          <Controller
            control={control}
            name="timeZone"
            render={({ field }) => (
              <Select
                {...field}
                disabled={state.locked.timeZone}
                searchable
                options={[
                { value: "", label: `Organisation default (${state.organisation.timeZone})` },
                ...timeZoneOptions(state.value.timeZone ?? undefined),
                ]}
                error={errors.timeZone?.message}
              />
            )}
          />
        </FieldLabel>
      </SettingsSection>

      <SettingsSection title="Display" description="How the app looks for you.">
        <FieldLabel label="Text size" hint="Scales all text and spacing.">
          <Controller
            control={control}
            name="textSize"
            render={({ field }) => (
              <select
                value={field.value}
                onChange={(e) => field.onChange(Number(e.target.value))}
                className="h-10 w-40 rounded-lg border border-gray-300 bg-white px-3 text-sm outline-none focus:border-priori-purple"
              >
                {TEXT_SIZES.map((size) => (
                  <option key={size} value={size}>
                    {size}%
                  </option>
                ))}
              </select>
            )}
          />
        </FieldLabel>
        <FieldLabel label="Table density" hint="Compact fits more rows on screen.">
          <Controller
            control={control}
            name="density"
            render={({ field }) => (
              <Select
                {...field}
                options={[
                { value: "comfortable", label: "Comfortable" },
                { value: "compact", label: "Compact" },
                ]}
              />
            )}
          />
        </FieldLabel>
        <Controller
          control={control}
          name="reducedMotion"
          render={({ field }) => (
            <Toggle
              checked={field.value}
              onChange={field.onChange}
              label="Reduce motion (turn off animations and transitions)"
            />
          )}
        />
      </SettingsSection>

      <SettingsSection title="Working" description="Where you start and how lists open.">
        <FieldLabel label="Landing page" hint="Where you arrive after signing in.">
          <Controller
            control={control}
            name="landingPage"
            render={({ field }) => (
              <Select
                {...field}
                options={state.landingPages.map((path) => ({
                value: path,
                label: LANDING_PAGE_LABELS[path] ?? path,
                }))}
              />
            )}
          />
        </FieldLabel>
        <FieldLabel label="Rows per page" hint="How many rows lists show when they open.">
          <Controller
            control={control}
            name="rowsPerPage"
            render={({ field }) => (
              <select
                value={field.value}
                onChange={(e) => field.onChange(Number(e.target.value))}
                className="h-10 w-40 rounded-lg border border-gray-300 bg-white px-3 text-sm outline-none focus:border-priori-purple"
              >
                {ROWS.map((rows) => (
                  <option key={rows} value={rows}>
                    {rows}
                  </option>
                ))}
              </select>
            )}
          />
        </FieldLabel>
      </SettingsSection>

      <SaveRow saving={isSubmitting} saved={saved} error={error} label="Save preferences" />
    </form>
  );
}
