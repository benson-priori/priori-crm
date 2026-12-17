import type { StatementSource } from "@/components/statements/source";
import type { Schema } from "@/lib/schema";
import { CUSTOMER_WORDS, customerStatementData } from "@/lib/statements/customer";
import { customerName, type CustomerDetail } from "@/services/customers";
import { getStatement, type StatementPath } from "@/services/statements";

/** Where a customer's statement is in the API, and its page. */
export const customerStatementPath = (id: string): StatementPath =>
  `customers/${id}/statement`;
export const customerStatementPage = (id: string) => `/customers/${id}/statement`;

/**
 * A customer's statement, for the shared statement components. It is offered
 * with the invoices module, so the invoices on it can always be opened.
 */
export const customerStatement = ({
  customer,
  financial_summaries: money,
}: CustomerDetail): StatementSource => ({
  path: customerStatementPath(customer.id),
  page: customerStatementPage(customer.id),
  name: customerName(customer),
  words: CUSTOMER_WORDS,
  currencies: money.map(({ currency }) => currency),
  load: async (at, signal) =>
    customerStatementData(
      await getStatement<Schema<"CustomerStatement">>(at, signal)
    ),
  documentPage: (id) => `/invoices/${id}`,
  canEmail: true,
});
