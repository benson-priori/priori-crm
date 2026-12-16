import type { RouteObject } from "react-router-dom";

import { RequireAccess } from "@/components/guards/RequireAccess";
import type { RouteHandle } from "@/components/layout/Shell";
import type { Section } from "@/lib/sections";
import { NotBuiltPage } from "@/pages/NotBuiltPage";

/** Pages with a guard of their own, such as a tab that needs another module. */
export const guarded = (by: Section, children: RouteObject[]): RouteObject => ({
  element: <RequireAccess section={by} />,
  children,
});

/**
 * A section of the app: its address, guard and breadcrumb. `children` are
 * its pages, relative to its address. Without them it says it is not ready.
 *
 *   section(SECTIONS.customers, [
 *     { index: true, lazy: page(() => import("@/pages/customers/ListPage")) },
 *     { path: ":id", lazy: page(() => import("@/pages/customers/DetailPage")) },
 *   ])
 */
export function section(
  of: Section,
  children: RouteObject[] = [
    { index: true, element: <NotBuiltPage section={of} /> },
    { path: "*", element: <NotBuiltPage section={of} /> },
  ]
): RouteObject {
  return {
    path: of.path,
    element: <RequireAccess section={of} />,
    handle: { section: of } satisfies RouteHandle,
    children,
  };
}
