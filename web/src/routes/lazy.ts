import type { ComponentType } from "react";

/** A page in a file of its own, loaded when it is first opened. */
export const page =
  (load: () => Promise<{ default: ComponentType }>) => async () => ({
    Component: (await load()).default,
  });
