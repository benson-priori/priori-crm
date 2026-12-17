/** Files attached to an order or an expense. */
import { apiFile, apiSend } from "@/lib/api";
import { attachmentType } from "@/lib/attachments";
import { fileBody, saveFile } from "@/lib/files";
import type { Schema } from "@/lib/schema";

/** What they are attached to, such as "expenses/<id>". */
export type AttachedTo = `${"expenses" | "purchase-orders"}/${string}`;

export type Attachment = Pick<
  Schema<"ExpenseDocumentResponse">,
  "id" | "filename" | "file_size_bytes" | "uploaded_at"
>;

/** `source` is where in the app it was attached. */
export function attachFile(
  to: AttachedTo,
  file: File,
  source: "form" | "view"
): Promise<Attachment> {
  const body = fileBody(
    new File([file], file.name, { type: attachmentType(file.name) })
  );
  body.append("source", source);
  return apiSend<Attachment>("POST", `${to}/documents`, body);
}

/** Saved to disk, never opened in the app. */
export async function downloadAttachment(
  to: AttachedTo,
  { id, filename }: Attachment
): Promise<void> {
  const { blob } = await apiFile(`${to}/documents/${id}/download`);
  saveFile(blob, filename);
}

export const deleteAttachment = (to: AttachedTo, id: string) =>
  apiSend<unknown>("DELETE", `${to}/documents/${id}`);
