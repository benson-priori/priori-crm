/**
 * The pages of Settings, in the groups of the list beside them. The list and
 * the routes are both built from this, as with SECTIONS.
 */
import {
  Banknote,
  Blocks,
  CalendarDays,
  ChartNoAxesColumn,
  Coins,
  Hash,
  History,
  IdCard,
  Landmark,
  Mail,
  Palette,
  ShieldCheck,
  Target,
  Users,
  type LucideIcon,
} from "lucide-react";

import type { Role } from "@/lib/roles";
import { SECTIONS, type Module, type Section } from "@/lib/sections";

const settingsPage = (
  path: string,
  label: string,
  icon: LucideIcon,
  role: Role = "manager",
  modules: readonly Module[] = []
): Section => ({
  path: `${SECTIONS.settings.path}/${path}`,
  label,
  icon,
  role,
  modules,
});

export const SETTINGS_PAGES = {
  organisations: SECTIONS.organisations,
  company: settingsPage("company", "Company details", IdCard),
  modules: settingsPage("modules", "Modules", Blocks, "admin"),
  salesDesk: settingsPage("sales-desk", "Sales Desk", Target, "manager", ["sales_desk"]),
  currencies: settingsPage("currencies", "Currencies", Coins),
  money: settingsPage("money", "Money and tax", Banknote),
  payments: settingsPage("payment-details", "Payment details", Landmark),
  reports: settingsPage("reports", "Reports", ChartNoAxesColumn),
  branding: settingsPage("branding", "Document branding", Palette),
  documents: settingsPage("documents", "Numbering and terms", Hash),
  formats: settingsPage("formats", "Dates and formats", CalendarDays),
  email: settingsPage("email", "Name and email", Mail),
  members: settingsPage("members", "Members", Users, "admin"),
  security: settingsPage("security", "Security", ShieldCheck, "admin"),
  history: settingsPage("history", "History", History, "admin"),
} satisfies Record<string, Section>;

export type SettingsPageKey = keyof typeof SETTINGS_PAGES;

export const SETTINGS_GROUPS: readonly {
  label: string;
  pages: readonly SettingsPageKey[];
}[] = [
  { label: "Organisation", pages: ["organisations", "company", "email", "modules", "salesDesk"] },
  { label: "Money", pages: ["currencies", "money", "payments", "reports"] },
  { label: "Documents", pages: ["branding", "documents", "formats"] },
  { label: "People", pages: ["members", "security", "history"] },
];
