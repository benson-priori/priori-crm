/** What recording a payment needs, whether money comes in or goes out. */
import type { Choice } from "@/components/ui/Combobox";
import { formatMoney } from "@/lib/formats";
import type { Schema } from "@/lib/schema";

/** An invoice or an expense that a payment can be for. */
export interface Payable extends Choice {
  currency: string;
  balance: string;
  /** Its own date: a payment cannot be before it. */
  date: string;
}

export const payable = ({
  id,
  reference,
  party,
  currency,
  balance,
  date,
}: Omit<Payable, "label" | "detail"> & {
  reference: string;
  /** Whose it is, when that is not known already. */
  party?: string | undefined;
}): Payable => ({
  id,
  label: reference,
  detail: [party, `${formatMoney(balance, currency)} to pay`]
    .filter(Boolean)
    .join(" · "),
  currency,
  balance,
  date,
});

/** Invoices and expenses take the same details of a payment. */
export type NewPayment = Schema<"PaymentCreate"> &
  Schema<"ExpensePaymentCreate">;
export type PaymentTotal = Schema<"PaymentTotal">;
