/**
 * Platform-operator API client (ADR-0011, issue #62 Phase B).
 *
 * Wraps the /platform routes, all gated server-side on
 * require_role(PLATFORM_OPERATOR). Entitlements are commercial grants made
 * by the platform operator, not tenant preferences: this client is the only
 * write path the frontend has (the tenant-facing PATCH was removed in !56).
 *
 * Response types derive from the generated OpenAPI contract
 * (`@/lib/apiTypes`) — never hand-mirrored.
 */

import { apiGet, apiPatch, apiPost } from "@/lib/api";
import type { Schema } from "@/lib/apiTypes";

export type PlatformOwnerSummary = Schema<"PlatformOwnerSummary">;
export type PlatformOwnersResponse = Schema<"PlatformOwnersResponse">;
export type ModuleSettingState = Schema<"ModuleSettingState">;
export type ModuleSettingsResponse = Schema<"ModuleSettingsResponse">;
export type OrganisationCreate = Schema<"OrganisationCreate">;
export type OrganisationUpdate = Schema<"OrganisationUpdate">;
export type PlatformAuditEntry = Schema<"PlatformAuditEntry">;
export type PlatformAuditPage = Schema<"PlatformAuditPage">;

/** Identity-only owner listing (id + display name) for the console. */
export function listPlatformOwners(): Promise<PlatformOwnersResponse> {
  return apiGet<PlatformOwnersResponse>("platform/owners");
}

/**
 * Every module with its RESOLVED entitlement state for one owner (a missing
 * override row means enabled) plus the essential flag. 404s on unknown ids —
 * the platform surface never creates owner profiles implicitly.
 */
export function getOwnerModuleSettings(
  ownerId: string
): Promise<ModuleSettingsResponse> {
  return apiGet<ModuleSettingsResponse>(`platform/owners/${ownerId}/modules`);
}

/**
 * Grant or revoke one toggleable module for one owner. The backend audits
 * every change and rejects essential modules with a 422. Callers must treat
 * this pessimistically: refetch the entitlement table after the PATCH
 * resolves instead of trusting optimistic local state.
 */
export function setOwnerModuleEnabled(
  ownerId: string,
  moduleKey: string,
  enabled: boolean
): Promise<ModuleSettingState> {
  return apiPatch<ModuleSettingState>(
    `platform/owners/${ownerId}/modules/${moduleKey}`,
    { enabled }
  );
}

/** Create an organisation and invite its first admin (409 on a taken slug). */
export function createPlatformOwner(
  body: OrganisationCreate
): Promise<PlatformOwnerSummary> {
  return apiPost<PlatformOwnerSummary>("platform/owners", body);
}

/** Rename, re-slug, suspend or reactivate an organisation. */
export function updatePlatformOwner(
  ownerId: string,
  body: OrganisationUpdate
): Promise<PlatformOwnerSummary> {
  return apiPatch<PlatformOwnerSummary>(`platform/owners/${ownerId}`, body);
}

/** Audited actions across organisations, newest first. */
export function listPlatformAudit(params: {
  page: number;
  perPage: number;
  organisationId?: string;
}): Promise<PlatformAuditPage> {
  return apiGet<PlatformAuditPage>("platform/audit", params);
}
