import type { ReactNode } from "react";

import { Spinner } from "@/components/ui/Spinner";

/** A message that takes the whole window, when there is no shell to put it in. */
export function FullPage({ children }: { children: ReactNode }) {
  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <div className="flex w-full max-w-100 flex-col gap-2 rounded-card bg-surface p-5 shadow-card">
        {children}
      </div>
    </main>
  );
}

export function FullPageLoading() {
  return (
    <div
      role="status"
      aria-label="Loading"
      className="grid min-h-dvh place-items-center text-accent"
    >
      <Spinner size={24} />
    </div>
  );
}
