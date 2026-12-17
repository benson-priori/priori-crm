/**
 * Statements of account, for customers and vendors alike. `path` is the
 * statement's place in the API, such as "customers/<id>/statement".
 */
import { apiGet, type Query } from "@/lib/api";
import type { FileAt } from "@/services/files";

export type StatementPath = `${"customers" | "vendors"}/${string}/statement`;

/** Which statement: whose, and its period and currency. Without a query, the last 12 months. */
export interface StatementAt {
  path: StatementPath;
  query?: Query | undefined;
}

export const getStatement = <T>(
  { path, query }: StatementAt,
  signal?: AbortSignal
) => apiGet<T>(path, query, signal);

/** Its PDF: the one that is also emailed. */
export const statementPdf = ({ path, query }: StatementAt): FileAt => ({
  path: `${path}/pdf`,
  query,
});

export const statementExcel = ({ path, query }: StatementAt): FileAt => ({
  path: `${path}/excel`,
  query,
});
