import { Navigate } from "react-router-dom";

import { SETTINGS_PAGES } from "@/lib/settings/pages";
import { useOrganisation } from "@/providers/organisation-context";

/** "Settings" opens the list of organisations, or for managers the company. */
export function SettingsIndex() {
  const { can } = useOrganisation();
  const first = can(SETTINGS_PAGES.organisations)
    ? SETTINGS_PAGES.organisations
    : SETTINGS_PAGES.company;
  return <Navigate to={first.path} replace />;
}
