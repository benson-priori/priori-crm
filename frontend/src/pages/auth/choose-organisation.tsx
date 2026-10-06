/**
 * Choose an organisation — the sign-in step for someone who belongs to
 * several and has not picked a default.
 *
 * The code step hands over a choice token (valid ten minutes, used once) and
 * the organisations; choosing one finishes the sign-in there. "Always open
 * this one" makes it the default, so the next sign-in skips this step.
 */

import { ArrowLeft, Building2, Check } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import BottomRightCorner from "@/assets/bottom-right-corner.svg";
import TopLeftCorner from "@/assets/top-left-corner.svg";
import { Button } from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { useAuth } from "@/hooks/auth-context";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { OrganisationOption } from "@/services/authApi";

interface ChooseLocationState {
  choiceToken?: string;
  organisations?: OrganisationOption[];
  redirectTo?: string;
}

const ROLE_LABELS: Record<string, string> = {
  admin: "Admin",
  manager: "Manager",
  member: "Member",
};

export default function ChooseOrganisationPage() {
  const { selectOrganisation } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const state = (location.state as ChooseLocationState | null) ?? {};
  const organisations = state.organisations ?? [];

  const [chosen, setChosen] = useState<string>(organisations[0]?.id ?? "");
  const [makeDefault, setMakeDefault] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Reached without a choice (a reload, a bookmark): start again.
  useEffect(() => {
    if (!state.choiceToken || organisations.length === 0) {
      navigate("/login", { replace: true });
    }
  }, [state.choiceToken, organisations.length, navigate]);

  async function handleContinue() {
    if (!state.choiceToken || !chosen) return;
    setError(null);
    setSubmitting(true);
    try {
      await selectOrganisation(state.choiceToken, chosen, makeDefault);
      navigate(state.redirectTo ?? "/", { replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "This sign-in has expired. Go back and sign in again."
          : err instanceof Error
            ? err.message
            : "Something went wrong. Please try again."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-white relative flex items-center justify-center overflow-hidden">
      <img
        src={TopLeftCorner}
        alt=""
        aria-hidden="true"
        className="absolute left-0 top-0 pointer-events-none select-none"
        style={{ width: 183, height: 322 }}
      />
      <img
        src={BottomRightCorner}
        alt=""
        aria-hidden="true"
        className="absolute right-0 bottom-0 pointer-events-none select-none"
        style={{ width: 257, height: 394 }}
      />

      <div className="w-full max-w-156 bg-gray-100 border border-gray-200 rounded-4xl flex flex-col gap-8 p-12 z-10">
        <div className="space-y-8">
          <div className="flex justify-center">
            <img src="/logo.svg" alt="Business Central" className="h-20 object-contain" />
          </div>
          <div className="text-center">
            <h1 className="text-[24px] font-bold text-cocoa mb-2">Choose an organisation</h1>
            <p className="text-gray-700 text-[20px]">
              You belong to more than one. You can switch at any time from the menu at the top.
            </p>
          </div>
        </div>

        <div role="radiogroup" aria-label="Organisations" className="flex flex-col gap-3">
          {organisations.map((organisation) => {
            const selected = organisation.id === chosen;
            return (
              <button
                key={organisation.id}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => setChosen(organisation.id)}
                disabled={submitting}
                className={cn(
                  "flex items-center gap-4 rounded-2xl border bg-white px-5 py-4 text-left transition-colors cursor-pointer",
                  selected
                    ? "border-priori-purple ring-1 ring-priori-purple"
                    : "border-gray-200 hover:border-gray-300"
                )}
              >
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-priori-purple/10 text-priori-purple">
                  <Building2 size={20} aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-base font-semibold text-cocoa">
                    {organisation.name}
                  </span>
                  <span className="block text-sm text-gray-600">
                    {ROLE_LABELS[organisation.role] ?? organisation.role}
                  </span>
                </span>
                {selected && <Check size={20} className="shrink-0 text-priori-purple" aria-hidden="true" />}
              </button>
            );
          })}
        </div>

        <Checkbox
          id="make-default"
          label="Always open this organisation when I sign in"
          checked={makeDefault}
          onChange={(event) => setMakeDefault(event.target.checked)}
          disabled={submitting}
        />

        {error && (
          <p role="alert" className="text-xs text-red-500 -mt-4">
            {error}
          </p>
        )}

        <div className="flex items-center justify-between gap-4">
          <Button
            type="button"
            variant="outline"
            size="lg"
            disabled={submitting}
            onClick={() => navigate("/login", { replace: true })}
            className="w-full"
          >
            <ArrowLeft />
            Back
          </Button>
          <Button
            type="button"
            variant="primary"
            size="lg"
            loading={submitting}
            disabled={!chosen}
            onClick={() => void handleContinue()}
            className="w-full"
          >
            Continue
          </Button>
        </div>
      </div>
    </div>
  );
}
