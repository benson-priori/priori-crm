/** The form of "My preferences": the person's name, and how the app looks for them. */
import { z } from "zod";

import { SECTIONS } from "@/lib/sections";
import type { Option } from "@/lib/settings/options";
import { profileSchema } from "@/lib/settings/schemas";

const orNone = z.string().transform((value) => value || null);

export const preferencesSchema = profileSchema.extend({
  locale: orNone,
  timeZone: orNone,
  clock: z.enum(["organisation", "12h", "24h"]),
  textSize: z.string().transform(Number),
  density: z.enum(["comfortable", "compact"]),
  reducedMotion: z.boolean(),
  landingPage: z.string(),
  rowsPerPage: z.string().transform(Number),
  defaultOrganisationId: orNone,
  notifyDealAssigned: z.boolean(),
  notifyInvoiceOverdue: z.boolean(),
});

export type PreferencesInput = z.input<typeof preferencesSchema>;

export const PERSONAL_CLOCKS: readonly Option[] = [
  { value: "organisation", label: "As the organisation" },
  { value: "12h", label: "12-hour (2:30 pm)" },
  { value: "24h", label: "24-hour (14:30)" },
];

export const TEXT_SIZES: readonly Option[] = [
  { value: "100", label: "Normal" },
  { value: "110", label: "Large (110%)" },
  { value: "125", label: "Larger (125%)" },
  { value: "150", label: "Largest (150%)" },
];

export const DENSITIES: readonly Option[] = [
  { value: "comfortable", label: "Comfortable" },
  { value: "compact", label: "Compact, with more rows on screen" },
];

export const ROWS_PER_PAGE: readonly Option[] = ["10", "20", "50", "100"].map(
  (value) => ({ value, label: value })
);

/** The API's landing pages that are called something else here. */
const LANDING_NAMES: Record<string, string> = {
  "/sales-desk": SECTIONS.salesDesk.label,
  "/reports": SECTIONS.salesReport.label,
};

export const landingName = (path: string): string =>
  LANDING_NAMES[path] ??
  Object.values(SECTIONS).find((section) => section.path === path)?.label ??
  path;
