/**
 * Statements of account, for customers and vendors alike. `path` is the
 * statement's place in the API, such as "customers/<id>/statement".
 */
import { apiFile, apiGet, type ApiFile, type Query } from "@/lib/api";
import { saveFile } from "@/lib/files";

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

export const getStatementPdf = (
  { path, query }: StatementAt,
  signal?: AbortSignal
): Promise<ApiFile> => apiFile(`${path}/pdf`, query, signal);

export async function downloadStatementPdf(at: StatementAt): Promise<void> {
  const { blob, filename } = await getStatementPdf(at);
  saveFile(blob, filename ?? "Statement.pdf");
}

export async function downloadStatementExcel({
  path,
  query,
}: StatementAt): Promise<void> {
  const { blob, filename } = await apiFile(`${path}/excel`, query);
  saveFile(blob, filename ?? "Statement.xlsx");
}
