import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";

import { AuthHeading } from "@/components/layout/AuthHeading";
import { Avatar } from "@/components/ui/Avatar";
import { Checkbox } from "@/components/ui/Inputs";
import { Spinner } from "@/components/ui/Spinner";
import { FormError } from "@/components/ui/States";
import { errorMessage } from "@/lib/errors";
import { ROLE_LABELS, toRole } from "@/lib/roles";
import { useAuth } from "@/providers/auth-context";
import { chooseOrganisation } from "@/services/auth";

export default function ChooseOrganisationPage() {
  const { choice, setChoice } = useAuth();
  const { state } = useLocation();
  const [makeDefault, setMakeDefault] = useState(false);
  const [opening, setOpening] = useState<string>();
  const [error, setError] = useState<string>();

  if (!choice) return <Navigate to="/login" replace state={state} />;

  const open = async (organisationId: string) => {
    setOpening(organisationId);
    setError(undefined);
    try {
      await chooseOrganisation({
        choiceToken: choice.choiceToken,
        organisationId,
        makeDefault,
        remember: choice.remember,
      });
      // This browser is signed in now, and GuestOnly moves on.
      setChoice(null);
    } catch (reason) {
      setOpening(undefined);
      setError(errorMessage(reason));
    }
  };

  return (
    <>
      <AuthHeading title="Choose an organisation">
        You can switch to another one at any time.
      </AuthHeading>
      <ul className="mb-4 flex max-h-[45dvh] flex-col gap-2 overflow-y-auto p-0.5">
        {choice.organisations.map(({ id, name, role }) => (
          <li key={id}>
            <button
              type="button"
              disabled={opening !== undefined}
              onClick={() => void open(id)}
              className="flex w-full items-center gap-3 rounded-panel border border-line-2 px-3 py-2.5 text-start enabled:hover:border-accent-200 enabled:hover:bg-hover disabled:opacity-60"
            >
              <Avatar square name={name} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-md font-medium text-head">
                  {name}
                </span>
                <span className="block text-xs text-muted">
                  {ROLE_LABELS[toRole(role)]}
                </span>
              </span>
              {opening === id ? (
                <Spinner size={16} />
              ) : (
                <ChevronRight
                  size={16}
                  aria-hidden
                  className="shrink-0 text-subtle rtl:rotate-180"
                />
              )}
            </button>
          </li>
        ))}
      </ul>
      <Checkbox
        checked={makeDefault}
        onChange={(event) => setMakeDefault(event.target.checked)}
        label="Open this one every time I sign in"
      />
      <div className="mt-4 flex flex-col gap-4">
        <FormError message={error} />
        <Link
          to="/login"
          state={state}
          onClick={() => setChoice(null)}
          className="w-fit text-sm font-medium text-accent hover:underline"
        >
          Start again
        </Link>
      </div>
    </>
  );
}
