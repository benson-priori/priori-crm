import { Hammer } from "lucide-react";

import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";
import type { Section } from "@/lib/sections";

/** For every screen that is still to come. It never shows made-up data. */
export function NotBuiltPage({ section }: { section: Section }) {
  return (
    <>
      <PageHeader title={section.label} />
      <div className="rounded-card bg-surface shadow-card">
        <EmptyState
          icon={Hammer}
          title="This screen is not ready yet"
          message="It is still being built. Keep using the current app for it; your data is the same in both."
        />
      </div>
    </>
  );
}
