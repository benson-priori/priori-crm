import { useOutletContext } from "react-router-dom";

import type { Vendor } from "@/services/vendors";

/** What the vendor page gives the tab that is open. */
export interface VendorOutlet {
  vendor: Vendor;
  /** Load the vendor again, after a change to what is owed to them. */
  reload: () => void;
}

export const useVendorOutlet = () => useOutletContext<VendorOutlet>();
