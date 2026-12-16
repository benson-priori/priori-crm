import { useOutletContext } from "react-router-dom";

import type { CustomerDetail } from "@/services/customers";

/** What the customer page gives the tab that is open. */
export interface CustomerOutlet {
  detail: CustomerDetail;
  /** Load the customer again, after a change to what they owe. */
  reload: () => void;
}

export const useCustomerOutlet = () => useOutletContext<CustomerOutlet>();
