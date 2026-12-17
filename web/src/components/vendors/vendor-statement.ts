import type { StatementSource } from "@/components/statements/source";
import type { Schema } from "@/lib/schema";
import { VENDOR_WORDS, vendorStatementData } from "@/lib/statements/vendor";
import { getStatement, type StatementPath } from "@/services/statements";
import type { Vendor } from "@/services/vendors";

/** Where a vendor's statement is in the API, and its page. */
export const vendorStatementPath = (id: string): StatementPath =>
  `vendors/${id}/statement`;
export const vendorStatementPage = (id: string) => `/vendors/${id}/statement`;

/** A vendor's statement, for the shared statement components. */
export const vendorStatement = (
  vendor: Vendor,
  may: {
    /** Without the expenses module an expense has no page to open. */
    openExpenses: boolean;
    email: boolean;
  }
): StatementSource => ({
  path: vendorStatementPath(vendor.id),
  page: vendorStatementPage(vendor.id),
  name: vendor.vendor_name,
  words: VENDOR_WORDS,
  currencies: vendor.statement_currencies ?? [vendor.currency],
  oneAtATime: true,
  load: async (at, signal) =>
    vendorStatementData(
      await getStatement<Schema<"VendorStatement">>(at, signal)
    ),
  documentPage: may.openExpenses ? (id) => `/expenses/${id}` : undefined,
  canEmail: may.email,
});
