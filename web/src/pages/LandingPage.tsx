import { Navigate } from "react-router-dom";

import { HOME, landingSection } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

/** "/": the page the person chose to start on, if they can still open it. */
export default function LandingPage() {
  const { context, can } = useOrganisation();
  const section = landingSection(context.preferences.landingPage);
  return <Navigate to={can(section) ? section.path : HOME} replace />;
}
