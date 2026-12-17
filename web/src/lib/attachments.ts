/**
 * Files attached to an order or an expense. The API checks the type, the
 * size and what is really inside; this says what is wrong before sending.
 */
const TYPES: Readonly<Record<string, string>> = {
  pdf: "application/pdf",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  gif: "image/gif",
  webp: "image/webp",
  doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xls: "application/vnd.ms-excel",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  txt: "text/plain",
  csv: "text/csv",
};

/** For the `accept` of a file field. */
export const ATTACHMENT_TYPES = Object.keys(TYPES)
  .map((extension) => `.${extension}`)
  .join(",");

const extensionOf = (name: string) =>
  /\.([^.]+)$/.exec(name)?.[1]?.toLowerCase() ?? "";

/** Why a file cannot be attached, or null when it can. */
export function attachmentProblem(
  { name, size }: Pick<File, "name" | "size">,
  maxMegabytes: number
): string | null {
  if (!Object.hasOwn(TYPES, extensionOf(name))) {
    return `${name} is not a PDF, image, Word, Excel, text or CSV file.`;
  }
  if (size === 0) return `${name} is empty.`;
  return size > maxMegabytes * 1024 * 1024
    ? `${name} is larger than ${maxMegabytes} MB.`
    : null;
}

/**
 * The type a file is sent with. Windows calls a CSV file an Excel one, or
 * nothing at all, and the API would refuse it.
 */
export const attachmentType = (name: string): string =>
  TYPES[extensionOf(name)] ?? "application/octet-stream";

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kilobytes = bytes / 1024;
  return kilobytes < 1024
    ? `${Math.round(kilobytes)} KB`
    : `${(kilobytes / 1024).toFixed(1)} MB`;
}
