import { SECTIONS, type Section } from "@/lib/sections";

/** The parts of a company's page, each for who may open its section. */
export const COMPANY_TABS: readonly {
  path: string;
  label: string;
  section: Section;
}[] = [
  { path: "deals", label: "Deals", section: SECTIONS.pipeline },
  { path: "quotes", label: "Quotes", section: SECTIONS.deskQuotes },
  { path: "onboarding", label: "Onboarding", section: SECTIONS.onboarding },
  { path: "future", label: "Future", section: SECTIONS.future },
  { path: "activity", label: "Activity", section: SECTIONS.companies },
];
