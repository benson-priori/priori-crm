/**
 * Preselects the customer/vendor named by a `?customerId=` / `?vendorId=`
 * query parameter on the document create pages.
 *
 * Fetches rather than passing the id straight to the selector: the selectors
 * only learn a party's name when one is picked from their dropdown, so given
 * an id alone they render the id and a new quote shows a bare UUID.
 *
 * A stale or unauthorised id fails silently to an empty form; the user can
 * still pick a party from the selector.
 */
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { getCustomer } from "@/services/customerApi";
import { getVendor } from "@/services/vendorApi";
import type { DocumentInitialData } from "@/components/documents/DocumentEditor";
import type { PurchaseOrderInitialData } from "@/components/documents/PurchaseOrderEditor";

/** Preselect a customer from `?customerId=`, for quote and invoice creation. */
export function usePreselectedCustomer(): DocumentInitialData | undefined {
  const [searchParams] = useSearchParams();
  const customerId = searchParams.get("customerId") ?? "";
  const [initialData, setInitialData] = useState<DocumentInitialData>();

  useEffect(() => {
    if (!customerId) {
      setInitialData(undefined);
      return;
    }
    // Stops a slow response for an older id overwriting a newer one.
    let cancelled = false;
    void (async () => {
      try {
        const data = await getCustomer(customerId);
        if (cancelled) return;
        const c = data.customer;
        setInitialData({
          customerId: c.id,
          customer: {
            // display_name is derived; this chain matches the customer
            // detail page so the same person is labelled the same way.
            display_name:
              c.company_name ||
              `${c.first_name ?? ""} ${c.last_name ?? ""}`.trim() ||
              c.email ||
              "Unnamed customer",
            email: c.email,
            phone: c.phone,
            address: c.address ?? undefined,
            currency: c.currency,
          },
        });
      } catch {
        if (!cancelled) setInitialData(undefined);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [customerId]);

  return initialData;
}

/** Preselect a vendor from `?vendorId=`, for purchase-order creation. */
export function usePreselectedVendor(): PurchaseOrderInitialData | undefined {
  const [searchParams] = useSearchParams();
  const vendorId = searchParams.get("vendorId") ?? "";
  const [initialData, setInitialData] = useState<PurchaseOrderInitialData>();

  useEffect(() => {
    if (!vendorId) {
      setInitialData(undefined);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const v = await getVendor(vendorId);
        if (cancelled) return;
        setInitialData({
          vendorId: v.id,
          vendor: {
            vendor_name: v.vendor_name,
            email: v.email,
            phone_primary: v.phone_primary,
            phone_secondary: v.phone_secondary,
            address: v.address ?? undefined,
            currency: v.currency,
          },
        });
      } catch {
        if (!cancelled) setInitialData(undefined);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [vendorId]);

  return initialData;
}
