/**
 * Settings › Colours — the organisation's colours on screen and on documents.
 *
 * Primary, secondary and accent drive the app's theme tokens for everyone in
 * the organisation (lib/appearance.ts); the two document colours drive PDF
 * table headers and statement panels and, left empty, follow the secondary
 * and primary colours. Issued documents keep the colours they were issued
 * with (the owner snapshot freezes them).
 *
 * Colours that carry white text must reach WCAG AA (4.5:1) against white;
 * the API enforces this and the form warns before saving.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useForm, useWatch, type Path } from "react-hook-form";

import {
  FieldLabel,
  ReadOnlyNotice,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/LoadingState";
import { applyFieldErrors, useSettingsSection } from "@/hooks/useSettingsSection";
import { useUnsavedChanges } from "@/lib/unsaved-changes";
import type { ColourSettings } from "@/services/settingsApi";
import {
  contrastWithWhite,
  coloursSchema,
  type ColoursFormData,
} from "@/validations/settingsSchema";

const FIELDS: ReadonlyArray<{
  key: keyof ColoursFormData;
  label: string;
  hint: string;
  optional?: string;
}> = [
  { key: "primary", label: "Primary", hint: "Buttons, links and the selected menu entry." },
  { key: "secondary", label: "Secondary", hint: "Dark brand colour for headings and emphasis." },
  { key: "accent", label: "Accent", hint: "Highlights such as the Sent status and charts." },
  {
    key: "documentHeader",
    label: "Document table headers",
    hint: "Table headers on quotes, invoices, purchase orders and statements.",
    optional: "Same as secondary",
  },
  {
    key: "documentAccent",
    label: "Document summary panels",
    hint: "The summary panel on PDF statements.",
    optional: "Same as primary",
  },
];

const toForm = (value: ColourSettings): ColoursFormData => ({
  primary: value.primary,
  secondary: value.secondary,
  accent: value.accent,
  documentHeader: value.documentHeader ?? "",
  documentAccent: value.documentAccent ?? "",
});

const HEX = /^#[0-9a-fA-F]{6}$/;

export default function ColourSettingsPage() {
  const { section, loading, loadError, save } = useSettingsSection("colours");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const seeded = useRef(false);

  const {
    register,
    handleSubmit,
    reset,
    setValue,
    setError: setFieldError,
    control,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<ColoursFormData>({
    resolver: zodResolver(coloursSchema),
    defaultValues: {
      primary: "#912b90",
      secondary: "#2c1a54",
      accent: "#3ab3e5",
      documentHeader: "",
      documentAccent: "",
    },
  });
  useUnsavedChanges(isDirty);
  const values = useWatch({ control });

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset(toForm(section.value));
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading colours..." />;
  if (!section) {
    return <p className="text-sm text-red-700">{loadError ?? "Colours could not be loaded."}</p>;
  }

  const canEdit = section.canEdit;
  const defaults = toForm(section.defaults);

  const onSubmit = async (data: ColoursFormData) => {
    setError(null);
    try {
      const next = await save(
        {
          ...data,
          documentHeader: data.documentHeader || null,
          documentAccent: data.documentAccent || null,
        },
        note
      );
      reset(toForm(next.value));
      setNote("");
      setSaved(true);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, FIELDS.map((f) => f.key) as Path<ColoursFormData>[]));
    }
  };

  // What the preview shows: the form's values where valid, else the defaults.
  const pick = (key: keyof ColoursFormData, fallback: string) => {
    const value = values[key];
    return value && HEX.test(value) ? value : fallback;
  };
  const primary = pick("primary", defaults.primary);
  const secondary = pick("secondary", defaults.secondary);
  const accent = pick("accent", defaults.accent);
  const documentHeader = pick("documentHeader", secondary);
  const documentAccent = pick("documentAccent", primary);

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      onChange={() => setSaved(false)}
      noValidate
      className="max-w-5xl flex flex-col gap-8"
    >
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <SettingsSection
          title="Colours"
          description="Shown to everyone in your organisation as soon as you save."
          aside={
            canEdit && (
              <Button
                type="button"
                variant="outline-secondary"
                onClick={() => {
                  reset(defaults);
                  setSaved(false);
                }}
              >
                <RotateCcw size={16} /> Reset all
              </Button>
            )
          }
        >
          {FIELDS.map(({ key, label, hint, optional }) => {
            const value = values[key] ?? "";
            // An empty document colour follows its app colour; show that.
            const follows: Partial<Record<keyof ColoursFormData, string>> = {
              documentHeader: secondary,
              documentAccent: primary,
            };
            const swatch = HEX.test(value) ? value : (follows[key] ?? "#ffffff");
            const ratio = HEX.test(value) ? contrastWithWhite(value) : null;
            return (
              <FieldLabel
                key={key}
                label={label}
                hint={
                  <>
                    {hint}
                    {ratio !== null && key !== "accent" && (
                      <> Contrast with white text: {ratio.toFixed(1)}:1.</>
                    )}
                  </>
                }
              >
                <div className="flex items-center gap-3">
                  <input
                    type="color"
                    aria-label={`${label} colour picker`}
                    value={swatch}
                    disabled={!canEdit}
                    onChange={(e) =>
                      setValue(key, e.target.value, { shouldValidate: true, shouldDirty: true })
                    }
                    className="h-10 w-12 cursor-pointer rounded border border-gray-300 bg-white p-1 disabled:cursor-default"
                  />
                  <input
                    {...register(key)}
                    type="text"
                    disabled={!canEdit}
                    placeholder={optional ?? "#000000"}
                    spellCheck={false}
                    className="h-10 w-40 rounded-lg border border-gray-300 px-3 font-mono text-sm outline-none focus:border-priori-purple disabled:bg-gray-50"
                  />
                  {canEdit && value !== defaults[key] && (
                    <Button
                      type="button"
                      variant="link"
                      className="h-auto p-0 text-sm font-normal"
                      onClick={() => setValue(key, defaults[key], { shouldValidate: true, shouldDirty: true })}
                    >
                      {optional ? optional : "Use default"}
                    </Button>
                  )}
                </div>
                {errors[key]?.message && (
                  <span className="text-xs text-red-500">{errors[key]?.message}</span>
                )}
              </FieldLabel>
            );
          })}
        </SettingsSection>

        <ColourPreview
          primary={primary}
          secondary={secondary}
          accent={accent}
          documentHeader={documentHeader}
          documentAccent={documentAccent}
        />
      </div>

      {canEdit ? (
        <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
      ) : (
        <ReadOnlyNotice>Only an admin can change the organisation's colours.</ReadOnlyNotice>
      )}
    </form>
  );
}

function ColourPreview({
  primary,
  secondary,
  accent,
  documentHeader,
  documentAccent,
}: Readonly<{
  primary: string;
  secondary: string;
  accent: string;
  documentHeader: string;
  documentAccent: string;
}>) {
  return (
    <section className="flex flex-col gap-3" aria-label="Preview">
      <div>
        <h2 className="text-lg font-semibold text-gray-900">Preview</h2>
        <p className="text-sm text-gray-500">Updates as you type.</p>
      </div>
      <div className="flex flex-col gap-5 rounded-xl border border-gray-200 bg-white p-5">
        <div className="flex flex-col gap-2">
          <span className="text-xs font-semibold uppercase text-gray-500">In the app</span>
          <div className="flex flex-wrap items-center gap-3">
            <span className="rounded-lg px-4 py-2 text-sm font-medium text-white" style={{ background: primary }}>
              Save changes
            </span>
            <span
              className="rounded-lg border px-4 py-2 text-sm font-medium"
              style={{ borderColor: primary, color: primary }}
            >
              Export
            </span>
          </div>
          <span className="text-sm underline" style={{ color: primary }}>
            View invoice
          </span>
          <span className="text-base font-semibold" style={{ color: secondary }}>
            Quarterly summary
          </span>
          <span className="text-sm font-medium" style={{ color: accent }}>
            Sent
          </span>
        </div>
        <div className="flex flex-col gap-2">
          <span className="text-xs font-semibold uppercase text-gray-500">On documents</span>
          <div className="overflow-hidden rounded-lg border border-gray-200 text-xs">
            <div className="grid grid-cols-3 px-3 py-2 font-semibold text-white" style={{ background: documentHeader }}>
              <span>Item</span>
              <span className="text-right">Qty</span>
              <span className="text-right">Amount</span>
            </div>
            <div className="grid grid-cols-3 px-3 py-2 text-gray-700">
              <span>Consulting</span>
              <span className="text-right">2</span>
              <span className="text-right">24,000.00</span>
            </div>
          </div>
          <div className="rounded-lg px-3 py-2 text-xs font-semibold text-white" style={{ background: documentAccent }}>
            Statement summary
          </div>
        </div>
      </div>
    </section>
  );
}
