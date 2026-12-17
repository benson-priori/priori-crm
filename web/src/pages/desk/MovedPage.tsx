import { Navigate, useParams } from "react-router-dom";

import { SECTIONS } from "@/lib/sections";

const KEPT = ["pipeline", "companies", "quotes", "products", "onboarding"];

/**
 * An address of the Sales Desk in the current app, such as a link in an
 * email. Most parts have the same name here.
 */
export default function MovedPage() {
  const { "*": rest = "" } = useParams();
  const known = KEPT.includes(rest.split("/")[0] ?? "");
  return (
    <Navigate to={`${SECTIONS.desk.path}${known ? `/${rest}` : ""}`} replace />
  );
}
