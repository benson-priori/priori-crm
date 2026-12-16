/**
 * Settings › Sales Desk — the pipeline's stage probabilities and rep
 * quotas, and the onboarding checklist.
 *
 * Two forms, each saving part of the Sales Desk settings section; every save
 * is in Settings › History. New checklists use the saved tasks; existing ones
 * keep theirs. Products are not an organisation setting.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { Fragment, useEffect, useRef, useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";

import {
  FieldLabel,
  ReadOnlyNotice,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/LoadingState";
import { useSalesReps } from "@/hooks/useSalesReps";
import { applyFieldErrors, useSettingsSection } from "@/hooks/useSettingsSection";
import { DEAL_STAGES } from "@/lib/sales-desk-stages";
import { useUnsavedChanges } from "@/lib/unsaved-changes";
import { BILLING_CURRENCIES } from "@/services/salesDeskApi";
import type { DealStageKey } from "@/services/settingsApi";
import {
  onboardingTemplateSchema,
  pipelineSchema,
  type OnboardingTemplateFormData,
  type PipelineFormData,
} from "@/validations/settingsSchema";

// The API's stage values, in DEAL_STAGES order.
const STAGE_KEYS: readonly DealStageKey[] = [
  "activation",
  "qualification",
  "proposal_quote",
  "negotiation",
];

function fractionToPercent(fraction: string): string {
  return String(Number((Number(fraction) * 100).toFixed(2)));
}

function percentToFraction(percent: string): string {
  return String(Number((Number(percent) / 100).toFixed(4)));
}

/** The currencies this form shows; quotas in another are kept as they are. */
const QUOTA_CURRENCIES = BILLING_CURRENCIES;

type Quotas = Record<string, string>;

/** Stored quotas as form fields, empty where there is none. */
const quotaFields = (stored: Quotas): Quotas =>
  Object.fromEntries(QUOTA_CURRENCIES.map((currency) => [currency, stored[currency] ?? ""]));

/** The stored quotas with those of the form put in; an empty field removes one. */
function mergeQuotas(stored: Quotas = {}, entered: Quotas = {}): Quotas {
  const merged = { ...stored };
  for (const currency of QUOTA_CURRENCIES) {
    const value = entered[currency]?.trim();
    if (value) merged[currency] = value;
    else delete merged[currency];
  }
  return merged;
}

export default function SalesDeskSettingsPage() {
  const salesDesk = useSettingsSection("sales_desk");
  return (
    <div className="flex flex-col gap-10">
      <PipelineForm {...salesDesk} />
      <OnboardingForm {...salesDesk} />
    </div>
  );
}

type SalesDeskSection = ReturnType<typeof useSettingsSection<"sales_desk">>;

// Pipeline: stage probabilities and rep quotas

function PipelineForm({ section, loading, loadError, save }: SalesDeskSection) {
  const { reps, isLoading: repsLoading } = useSalesReps();
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const seeded = useRef(false);

  const {
    register,
    handleSubmit,
    reset,
    setError: setFieldError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<PipelineFormData>({ resolver: zodResolver(pipelineSchema) });
  useUnsavedChanges(isDirty);

  const toForm = (value: NonNullable<typeof section>["value"]): PipelineFormData => ({
    probabilities: Object.fromEntries(
      STAGE_KEYS.map((key) => [key, fractionToPercent(value.stageProbabilities[key] ?? "0")])
    ) as PipelineFormData["probabilities"],
    defaultQuota: quotaFields(value.defaultRepQuota),
    quotas: Object.fromEntries(
      Object.entries(value.repQuotas).map(([id, quotas]) => [id, quotaFields(quotas)])
    ),
  });

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset(toForm(section.value));
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading the pipeline settings..." />;
  if (!section) {
    return (
      <p className="text-sm text-red-700">{loadError ?? "The Sales Desk settings could not be loaded."}</p>
    );
  }
  const canEdit = section.canEdit;
  const current = section.value;

  const onSubmit = async (data: PipelineFormData) => {
    setError(null);
    // Reps no longer on the desk keep their quotas.
    const repQuotas = { ...current.repQuotas };
    for (const rep of reps) {
      repQuotas[rep.id] = mergeQuotas(current.repQuotas[rep.id], data.quotas[rep.id]);
    }
    try {
      const next = await save(
        {
          stageProbabilities: Object.fromEntries(
            STAGE_KEYS.map((key) => [key, percentToFraction(data.probabilities[key])])
          ) as Record<DealStageKey, string>,
          defaultRepQuota: mergeQuotas(current.defaultRepQuota, data.defaultQuota),
          repQuotas,
        },
        note
      );
      reset(toForm(next.value));
      setNote("");
      setSaved(true);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, []));
    }
  };

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      onChange={() => setSaved(false)}
      noValidate
      className="max-w-3xl flex flex-col gap-6"
    >
      <SettingsSection
        title="Pipeline"
        description="The chance a deal at each stage is won, used for the weighted pipeline value, and what each rep should win in a year, per currency. The dashboard measures a quarter against a quarter of it."
      >
        <div className="grid grid-cols-2 gap-5 md:grid-cols-4">
          {STAGE_KEYS.map((key, index) => (
            <FieldLabel key={key} label={DEAL_STAGES[index]}>
              <Input
                {...register(`probabilities.${key}`)}
                inputMode="decimal"
                suffix="%"
                disabled={!canEdit}
                error={errors.probabilities?.[key]?.message}
              />
            </FieldLabel>
          ))}
        </div>
        <div className="flex flex-col gap-3">
          <h3 className="text-sm font-semibold text-gray-900">Yearly quotas</h3>
          <div className="grid grid-cols-[minmax(0,1fr)_10rem_10rem] items-center gap-3">
            <span />
            {QUOTA_CURRENCIES.map((currency) => (
              <span key={currency} className="text-xs font-semibold text-gray-500">
                {currency}
              </span>
            ))}
            <span className="text-sm font-medium text-gray-800">Default</span>
            {QUOTA_CURRENCIES.map((currency) => (
              <Input
                key={currency}
                {...register(`defaultQuota.${currency}`)}
                aria-label={`Default yearly quota in ${currency}`}
                inputMode="decimal"
                placeholder="No quota"
                disabled={!canEdit}
                error={errors.defaultQuota?.[currency]?.message}
              />
            ))}
            {reps.map((rep) => (
              <Fragment key={rep.id}>
                <span className="text-sm text-gray-800">{rep.name}</span>
                {QUOTA_CURRENCIES.map((currency) => (
                  <Input
                    key={currency}
                    {...register(`quotas.${rep.id}.${currency}`)}
                    aria-label={`Yearly quota for ${rep.name} in ${currency}`}
                    inputMode="decimal"
                    placeholder="Default"
                    disabled={!canEdit}
                    error={errors.quotas?.[rep.id]?.[currency]?.message}
                  />
                ))}
              </Fragment>
            ))}
          </div>
          {repsLoading && <p className="text-sm text-gray-500">Loading the team...</p>}
          {!repsLoading && reps.length === 0 && (
            <p className="text-sm text-gray-500">No one is on the Sales Desk yet.</p>
          )}
          <p className="text-xs text-gray-500">
            Leave a rep&apos;s quota empty to use the default.
          </p>
        </div>
      </SettingsSection>
      {canEdit ? (
        <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
      ) : (
        <ReadOnlyNotice>Only an admin or a manager can change the pipeline settings.</ReadOnlyNotice>
      )}
    </form>
  );
}

// Onboarding checklist

function OnboardingForm({ section, loading, save }: SalesDeskSection) {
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
  } = useForm<OnboardingTemplateFormData>({ resolver: zodResolver(onboardingTemplateSchema) });
  const tasks = useFieldArray({ control, name: "tasks" });
  useUnsavedChanges(isDirty);

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset({ tasks: section.value.onboardingTasks.map((label) => ({ label })) });
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading the onboarding checklist..." />;
  if (!section) return null;
  const canEdit = section.canEdit;

  const onSubmit = async (data: OnboardingTemplateFormData) => {
    setError(null);
    try {
      const next = await save(
        { onboardingTasks: data.tasks.map((task) => task.label.trim()) },
        note
      );
      reset({ tasks: next.value.onboardingTasks.map((label) => ({ label })) });
      setNote("");
      setSaved(true);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, []));
    }
  };

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      onChange={() => setSaved(false)}
      noValidate
      className="max-w-3xl flex flex-col gap-6"
    >
      <SettingsSection
        title="Onboarding checklist"
        description="The tasks each new customer onboarding starts with, in order. Checklists already started keep their tasks."
        aside={
          <span className="text-xs text-gray-500">
            Version {section.value.onboardingTemplateVersion}
          </span>
        }
      >
        <div className="flex flex-col gap-3">
          {tasks.fields.map((row, index) => (
            <div key={row.id} className="grid grid-cols-[2rem_minmax(0,1fr)_auto] items-start gap-3">
              <span className="pt-2.5 text-right text-sm text-gray-500">{index + 1}.</span>
              <Input
                {...register(`tasks.${index}.label`)}
                aria-label={`Task ${index + 1}`}
                disabled={!canEdit}
                error={errors.tasks?.[index]?.label?.message}
              />
              <RowControls
                index={index}
                count={tasks.fields.length}
                onMove={tasks.move}
                onRemove={tasks.remove}
                label={`task ${index + 1}`}
                disabled={!canEdit}
              />
            </div>
          ))}
          {errors.tasks?.root?.message && (
            <p className="text-xs text-red-500">{errors.tasks.root.message}</p>
          )}
          {canEdit && tasks.fields.length < 20 && (
            <div>
              <Button
                type="button"
                variant="outline-secondary"
                size="sm"
                onClick={() => {
                  tasks.append({ label: "" });
                  setSaved(false);
                }}
              >
                <Plus size={14} /> Add task
              </Button>
            </div>
          )}
        </div>
      </SettingsSection>
      {canEdit ? (
        <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
      ) : (
        <ReadOnlyNotice>Only an admin or a manager can change the onboarding checklist.</ReadOnlyNotice>
      )}
    </form>
  );
}

/** Move up, move down and remove for one row; the last row cannot be removed. */
function RowControls({
  index,
  count,
  onMove,
  onRemove,
  label,
  disabled = false,
}: Readonly<{
  index: number;
  count: number;
  onMove: (from: number, to: number) => void;
  onRemove: (index: number) => void;
  label: string;
  disabled?: boolean;
}>) {
  const iconButton =
    "h-10 w-8 rounded-md text-gray-500 hover:bg-gray-100 hover:text-gray-800 disabled:opacity-30 disabled:hover:bg-transparent";
  return (
    <div className="flex items-center">
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className={iconButton}
        onClick={() => onMove(index, index - 1)}
        disabled={disabled || index === 0}
        aria-label={`Move ${label} up`}
      >
        <ArrowUp size={16} />
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className={iconButton}
        onClick={() => onMove(index, index + 1)}
        disabled={disabled || index === count - 1}
        aria-label={`Move ${label} down`}
      >
        <ArrowDown size={16} />
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className={iconButton}
        onClick={() => onRemove(index)}
        disabled={disabled || count <= 1}
        aria-label={`Remove ${label}`}
      >
        <Trash2 size={16} />
      </Button>
    </div>
  );
}
