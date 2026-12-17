import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { SETTINGS_PAGES } from "@/lib/settings/pages";
import { useOrganisation } from "@/providers/organisation-context";

/** How a statement is worked out, and where to change that. */
export function SettingNote({ children }: { children: ReactNode }) {
  const { can } = useOrganisation();
  return (
    <p className="mt-3 px-0.5 text-xs text-muted">
      {children}{" "}
      {can(SETTINGS_PAGES.reports) && (
        <Link
          to={SETTINGS_PAGES.reports.path}
          className="font-medium text-accent hover:underline"
        >
          Change in Settings
        </Link>
      )}
    </p>
  );
}
