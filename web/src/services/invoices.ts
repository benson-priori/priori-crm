/** Invoices. */
import { apiFile, apiGet } from "@/lib/api";

/** The newest draft, or undefined when there is none. */
export async function getNewestDraft(): Promise<{ id: string } | undefined> {
  const page = await apiGet<{ items: { id: string }[] }>("invoices", {
    status: "draft",
    per_page: 1,
  });
  return page.items[0];
}

export const getInvoicePdf = (id: string, signal?: AbortSignal) =>
  apiFile(`invoices/${id}/pdf`, undefined, signal);
