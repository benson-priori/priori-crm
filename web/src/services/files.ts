/** Files the API makes, such as the PDF of a report. */
import { apiFile, type ApiFile, type Query } from "@/lib/api";
import { saveFile } from "@/lib/files";

/** Where a file is in the API, and what it is of. */
export interface FileAt {
  path: string;
  query?: Query | undefined;
}

export const getFile = (
  { path, query }: FileAt,
  signal?: AbortSignal
): Promise<ApiFile> => apiFile(path, query, signal);

/** Save it under the name the API gives it, or else under `name`. */
export async function downloadFile(at: FileAt, name: string): Promise<void> {
  const { blob, filename } = await getFile(at);
  saveFile(blob, filename ?? name);
}
