import {
  createBrowserRouter,
  Navigate,
  Outlet,
  ScrollRestoration,
  type RouteObject,
} from "react-router-dom";

import { FullPageLoading } from "@/components/layout/FullPage";
import { SECTIONS } from "@/lib/sections";
import { CrashPage } from "@/pages/errors/CrashPage";
import { authRoutes } from "@/routes/auth";
import { businessCentralRoutes } from "@/routes/business-central";
import { page } from "@/routes/lazy";
import { platformRoutes } from "@/routes/platform";
import { salesDeskRoutes } from "@/routes/sales-desk";

/**
 * Every component in one place, for building screens. Never in a release;
 * `vite build --mode gallery` makes a build with it, to check the policy.
 */
const galleryRoutes: RouteObject[] = import.meta.env.DEV ||
import.meta.env.MODE === "gallery"
  ? [
      {
        path: "/dev/components",
        lazy: page(() => import("@/pages/dev/GalleryPage")),
      },
    ]
  : [];

export const router = createBrowserRouter([
  {
    element: (
      <>
        <ScrollRestoration />
        <Outlet />
      </>
    ),
    errorElement: <CrashPage />,
    hydrateFallbackElement: <FullPageLoading />,
    children: [
      authRoutes,
      {
        lazy: page(() => import("@/components/guards/RequireAuth")),
        children: [
          { index: true, lazy: page(() => import("@/pages/LandingPage")) },
          businessCentralRoutes,
          salesDeskRoutes,
          platformRoutes,
          // Addresses of the current app that moved.
          {
            path: "/sales-desk/*",
            lazy: page(() => import("@/pages/desk/MovedPage")),
          },
          {
            path: "/reports",
            element: <Navigate to={SECTIONS.salesReport.path} replace />,
          },
          ...galleryRoutes,
        ],
      },
      { path: "*", lazy: page(() => import("@/pages/errors/NotFoundPage")) },
    ],
  },
]);
