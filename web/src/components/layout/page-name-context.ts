import { createContext } from "react";

/** Where a page reports its name, for the shell around it. */
export const PageNameContext = createContext<(name: string | null) => void>(
  () => undefined
);
