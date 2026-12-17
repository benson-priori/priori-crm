/** The platform operator's screens: organisations and what was done in them. */
import { z } from "zod";

import { moduleName } from "./modules.ts";
import type { Schema } from "./schema.ts";
import { describeValue, fieldLabel, listChanges } from "./settings/history.ts";
import { companySchema } from "./settings/schemas.ts";
import type { StatusLook } from "./statuses.ts";
import { requiredText } from "./texts.ts";

/** Where they are. Outside every organisation, so not in `SECTIONS`. */
export const OPERATOR = "/operator";
export const OPERATOR_HISTORY = `${OPERATOR}/history`;

export const isOperatorPath = (path: string): boolean =>
  path === OPERATOR || path.startsWith(`${OPERATOR}/`);

const STATUSES: Record<string, StatusLook> = {
  active: { label: "Active", tone: "ok" },
  suspended: { label: "Suspended", tone: "warn" },
  removed: { label: "Removed", tone: "bad" },
};

/** The API types it as plain text. */
export const organisationStatus = (status: string): StatusLook =>
  STATUSES[status] ?? { label: status, tone: "neutral" };

/* Forms */

const MOST_IN_SLUG = 40;

export const renameSchema = z.object({
  name: companySchema.shape.fullName,
  slug: z
    .string()
    .trim()
    .toLowerCase()
    .regex(
      /^[a-z0-9][a-z0-9-]{0,38}[a-z0-9]$/,
      "Use 2 to 40 letters, digits and hyphens. Start and end with a letter or digit."
    ),
});

export const newOrganisationSchema = renameSchema.extend({
  adminFirstName: requiredText(100, "Enter their first name."),
  adminLastName: requiredText(100, "Enter their last name."),
  adminEmail: z
    .string()
    .trim()
    .max(255, "Use at most 255 characters.")
    .pipe(z.email("Enter an email address such as name@example.com.")),
});

/** "Acme Trading Ltd." is "acme-trading-ltd". */
export const suggestSlug = (name: string): string =>
  name
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+/, "")
    .slice(0, MOST_IN_SLUG)
    .replace(/-+$/, "");

/* History */

type AuditEntry = Pick<
  Schema<"PlatformAuditEntry">,
  "action" | "entityType" | "before" | "after"
>;

/**
 * What was done, in words. The values are only told for what an operator
 * manages: an organisation's records are not theirs to read.
 */
export function describeEvent({ action, entityType, before, after }: AuditEntry): {
  what: string;
  detail: string;
} {
  if (entityType === "owner_module_setting") {
    return {
      what: after?.enabled ? "Module turned on" : "Module turned off",
      detail: moduleName(describeValue(after?.module_key)),
    };
  }
  const what = fieldLabel(action.replaceAll(".", "_"));
  if (entityType !== "organisation") {
    return { what, detail: fieldLabel(entityType) };
  }
  return {
    what,
    detail: listChanges(before, after)
      .filter((change) => change.before !== change.after)
      .map((change) =>
        before
          ? `${change.label}: ${change.before} → ${change.after}`
          : `${change.label}: ${change.after}`
      )
      .join(", "),
  };
}
