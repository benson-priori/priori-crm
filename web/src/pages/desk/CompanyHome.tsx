import { Navigate } from "react-router-dom";

import { COMPANY_TABS } from "@/lib/sales-desk/company-tabs";
import { useOrganisation } from "@/providers/organisation-context";

/** A company without a tab in the address opens the first this person has. */
export default function CompanyHome() {
  const { can } = useOrganisation();
  const first = COMPANY_TABS.find(({ section }) => can(section));
  return <Navigate to={first?.path ?? "activity"} replace />;
}
