/**
 * Platform-operator console (issue #62, ADR-0011).
 *
 * Two views behind the same tabs the list pages use: the organisations (list,
 * create, edit, suspend / reactivate, module entitlements) and the platform
 * audit trail. The operator holds no organisation and no business data, so
 * nothing here calls an organisation-scoped endpoint.
 */

import { FilterTabs } from "@/components/ui/FilterTabs";
import { useState } from "react";
import { AuditPanel } from "./AuditPanel";
import { OrganisationsPanel } from "./OrganisationsPanel";

const TABS = [
  { key: "organisations", label: "Organisations" },
  { key: "audit", label: "Audit trail" },
];

export default function PlatformConsolePage() {
  const [activeTab, setActiveTab] = useState("organisations");

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4">
      <FilterTabs tabs={TABS} activeTab={activeTab} onTabChange={setActiveTab} />
      {activeTab === "organisations" ? <OrganisationsPanel /> : <AuditPanel />}
    </div>
  );
}
