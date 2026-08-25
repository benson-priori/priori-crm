/**
 * Preselects the customer/vendor named by a `?customerId=` / `?vendorId=`
 * query parameter on the document create pages.
 *
 * Why this fetches rather than just handing the id to the selector:
 * CustomerSelector and VendorSelector only ever learn a party's *name* when
 * the user picks one from their dropdown (or when it is passed in as a prop).
 * Given an id alone they fall back to rendering the id itself, so the header
 * of a brand-new quote would read as a bare UUID. Fetching here means the
 * "Create quote" action on a customer page lands on a form that already shows
 * that customer, with their currency and address, exactly as if it had been
 * chosen by hand.
 *
 * Failure is deliberately silent: a stale or unauthorised id leaves the form
 * empty rather than blocking creation behind an error the user cannot act on.
 * They can still pick a party from the selector, which is the same place they
 * would have started without the deep link.
 */
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { getCustomer } from "@/services/customerApi";
import { getVendor } from "@/services/vendorApi";
import type { DocumentInitialData } from "@/components/documents/DocumentEditor";
import type { PurchaseOrderInitialData } from "@/components/documents/PurchaseOrderEditor";

/** Preselect a customer from `?customerId=` — for quote and invoice creation. */
export function usePreselectedCustomer(): DocumentInitialData | undefined {
  const [searchParams] = useSearchParams();
  const customerId = searchParams.get("customerId") ?? "";
  const [initialData, setInitialData] = useState<DocumentInitialData>();

  useEffect(() => {
    if (!customerId) {
      setInitialData(undefined);
      return;
    }
    // Guards against a slow response for a previous id overwriting a newer
    // one, and against setting state after the page has been left.
    let cancelled = false;
    void (async () => {
      try {
        const data = await getCustomer(customerId);
        if (cancelled) return;
        const c = data.customer;
        setInitialData({
          customerId: c.id,
          customer: {
            // The customer record has no display_name — it is derived, and
            // this chain matches the customer detail page so the same person
            // is labelled identically in both places. Business customers are
            // named by company; individuals by first+last; email is the last
            // resort because both name fields are optional.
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
        // See the note above — leave the form empty and let them choose.
        if (!cancelled) setInitialData(undefined);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [customerId]);

  return initialData;
}

/** Preselect a vendor from `?vendorId=` — for purchase-order creation. */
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
