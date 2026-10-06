/**
 * Building blocks shared by the Settings pages: a titled section with its
 * card, and the save row (optional note, Save, confirmation or error).
 */

import { CheckCircle } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/Button";

export function SettingsSection({
  title,
  description,
  children,
  aside,
}: Readonly<{
  title: string;
  description?: ReactNode;
  children: ReactNode;
  aside?: ReactNode;
}>) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
          {description && <p className="text-sm text-gray-500">{description}</p>}
        </div>
        {aside}
      </div>
      <div className="flex flex-col gap-5 rounded-xl border border-gray-200 bg-white p-6">
        {children}
      </div>
    </section>
  );
}

export function FieldLabel({
  label,
  hint,
  children,
}: Readonly<{ label: string; hint?: ReactNode; children: ReactNode }>) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-sm font-semibold text-gray-800">{label}</span>
      {children}
      {hint && <span className="text-xs text-gray-500">{hint}</span>}
    </label>
  );
}

/** Shown instead of the save row when the person may only read the section. */
export function ReadOnlyNotice({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <p className="rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-600">
      {children}
    </p>
  );
}

export function SaveRow({
  saving,
  saved,
  error,
  note,
  onNoteChange,
  label = "Save changes",
}: Readonly<{
  saving: boolean;
  saved: boolean;
  error: string | null;
  note?: string;
  onNoteChange?: (note: string) => void;
  label?: string;
}>) {
  return (
    <div className="flex flex-col gap-3">
      {error && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-4">
        {onNoteChange && (
          <input
            type="text"
            value={note ?? ""}
            onChange={(e) => onNoteChange(e.target.value)}
            maxLength={500}
            placeholder="Note for the history (optional)"
            aria-label="Note for the history"
            className="h-10 w-72 rounded-lg border border-gray-300 bg-white px-3 text-sm outline-none focus:border-priori-purple"
          />
        )}
        <Button type="submit" variant="primary" loading={saving}>
          <CheckCircle size={18} /> {label}
        </Button>
        {saved && !error && <span className="text-sm text-green-700">Saved.</span>}
      </div>
    </div>
  );
}
