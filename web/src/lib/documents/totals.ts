/** The figures above a list, from the totals the API gives per currency. */
import { isZero } from "../numbers.ts";

/**
 * One figure of every currency, such as what is overdue in each. Currencies
 * without any are left out, and they are never added together.
 */
export function amountsOf<K extends string>(
  totals: readonly ({ currency: string } & Record<K, string>)[],
  figure: K
): { currency: string; amount: string }[] {
  return totals
    .map((total) => ({ currency: total.currency, amount: total[figure] }))
    .filter(({ amount }) => !isZero(amount));
}

/** How many there are in all currencies. Counts can be added, amounts not. */
export const countOf = <K extends string>(
  totals: readonly Record<K, number>[],
  figure: K
): number => totals.reduce((sum, total) => sum + total[figure], 0);
