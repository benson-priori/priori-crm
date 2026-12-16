/** The organisation as it appears on its documents, and its logo. */
import { apiFile, apiGet } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type OwnerProfile = Schema<"OwnerProfileResponse">;

export const getOwnerProfile = (signal?: AbortSignal) =>
  apiGet<OwnerProfile>("owner", undefined, signal);

/** The logo needs the sign-in, so it cannot be a plain image address. */
export const getOwnerLogo = (version: string, signal?: AbortSignal) =>
  apiFile("owner/logo", { v: version }, signal);
