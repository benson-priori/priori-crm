import { Navigate, useParams } from "react-router-dom";

import { SECTIONS } from "@/lib/sections";

/** A deal is below the pipeline, so the menu and the breadcrumbs show it. */
export default function MovedDealPage() {
  const { id } = useParams();
  return (
    <Navigate to={[SECTIONS.pipeline.path, id].filter(Boolean).join("/")} replace />
  );
}
