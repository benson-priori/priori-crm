import { useOutletContext } from "react-router-dom";

import type { CompanyDetail } from "@/services/companies";

/** What the company page gives the tab that is open. */
export interface CompanyOutlet {
  company: CompanyDetail;
  /** Load the company again, after a change to its figures. */
  reload: () => void;
}

export const useCompanyOutlet = () => useOutletContext<CompanyOutlet>();
