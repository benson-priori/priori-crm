import type { RouteObject } from "react-router-dom";

import { OPERATOR } from "@/lib/platform";
import { page } from "@/routes/lazy";

/** For the platform operator only: RequireAuth keeps everyone else out. */
export const platformRoutes: RouteObject = {
  path: OPERATOR,
  lazy: page(() => import("@/components/platform/OperatorShell")),
  children: [
    {
      index: true,
      lazy: page(() => import("@/pages/platform/OrganisationsPage")),
    },
    {
      path: "history",
      lazy: page(() => import("@/pages/platform/HistoryPage")),
    },
    {
      path: ":id",
      lazy: page(() => import("@/pages/platform/OrganisationPage")),
    },
  ],
};
