/**
 * Settings › History — every change to the organisation's settings and
 * members, newest first: when, who, which section, what it was and what it
 * became, and the note left with it. Admin only.
 */

import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/LoadingState";
import { formatDateTime } from "@/lib/formats";
import {
  getSettingsHistory,
  type SettingsHistoryEntry,
} from "@/services/settingsApi";

const PER_PAGE = 25;

// Field names the history stores (API names, camelCase or snake_case).
const FIELD_LABELS: Record<string, string> = {
  full_name: "Business name",
  location_watermark: "Location",
  tax_pin: "Tax ID/PIN",
  vat_enabled: "VAT registered",
  vat_rate: "VAT rate",
  default_terms_and_conditions: "Default terms",
  default_send_message: "Default send message",
  onboarding_task_template: "Onboarding tasks",
  deal_stage_probabilities: "Stage probabilities",
  rep_quarterly_targets: "Rep targets",
  defaultRepQuota: "Default yearly quota",
  repQuotas: "Yearly quotas",
  documentHeader: "Document table headers",
  documentAccent: "Document summary panels",
  kesPerUsd: "KES per USD",
  ratesAsOf: "Rates checked on",
  usdBilling: "New USD profiles",
  kesBilling: "New KES profiles",
  invoiceDueDays: "Invoice terms (days)",
  quoteValidDays: "Quote validity (days)",
  expenseDueDays: "Expense terms (days)",
  annualBillingDiscountPct: "Annual discount (%)",
  set: "Set",
  file: "File",
};

function label(field: string): string {
  if (FIELD_LABELS[field]) return FIELD_LABELS[field];
  const spaced = field.replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.length > 0 ? value.map(show).join("; ") : "—";
  if (typeof value === "object") {
    if (Object.keys(value).length === 0) return "—";
    const { name, ...rest } = value as Record<string, unknown>;
    const parts = Object.values(rest).map(show);
    // A named item (a price list product) reads "Name (price)".
    if (name !== undefined) {
      return parts.length > 0 ? `${String(name)} (${parts.join(", ")})` : String(name);
    }
    return Object.entries(rest)
      .map(([field, inner]) => `${label(field)}: ${show(inner)}`)
      .join(", ");
  }
  return String(value);
}

export default function SettingsHistoryPage() {
  const [items, setItems] = useState<SettingsHistoryEntry[]>([]);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Called from the effect (first page) and the "older" button; state is only
  // set once the request settles.
  const load = useCallback(async (next: number) => {
    try {
      const result = await getSettingsHistory(next, PER_PAGE);
      setItems((prev) => (next === 1 ? result.items : [...prev, ...result.items]));
      setHasNext(result.hasNext);
      setPage(next);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The history could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(1);
  }, [load]);

  if (loading && items.length === 0) return <LoadingState message="Loading history..." />;

  return (
    <div className="max-w-4xl flex flex-col gap-4">
      <div>
        <h2 className="text-lg font-semibold text-gray-900">History</h2>
        <p className="text-sm text-gray-500">
          Every change to the organisation&apos;s settings and members, newest first.
        </p>
      </div>
      {error && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>
      )}
      {items.length === 0 && !error && (
        <p className="rounded-xl border border-gray-200 bg-white px-4 py-6 text-sm text-gray-500">
          No changes yet.
        </p>
      )}
      <ol className="flex flex-col gap-3">
        {items.map((entry) => {
          const fields = Array.from(
            new Set([...Object.keys(entry.before ?? {}), ...Object.keys(entry.after ?? {})])
          );
          return (
            <li key={entry.id} className="rounded-xl border border-gray-200 bg-white p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-semibold text-gray-900">{entry.sectionTitle}</span>
                <span className="text-xs text-gray-500">
                  {formatDateTime(entry.createdAt)} · {entry.actor?.name ?? "System"}
                </span>
              </div>
              {fields.length > 0 && (
                <dl className="mt-2 grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1 text-sm">
                  {fields.map((field) => (
                    <div key={field} className="contents">
                      <dt className="text-gray-500">{label(field)}</dt>
                      <dd className="break-words text-gray-800">
                        <span className="text-gray-400 line-through">{show(entry.before?.[field])}</span>
                        {" → "}
                        <span>{show(entry.after?.[field])}</span>
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
              {entry.note && <p className="mt-2 text-sm italic text-gray-600">“{entry.note}”</p>}
            </li>
          );
        })}
      </ol>
      {hasNext && (
        <Button
          variant="outline-secondary"
          loading={loading}
          onClick={() => {
            setLoading(true);
            void load(page + 1);
          }}
        >
          Show older changes
        </Button>
      )}
    </div>
  );
}
