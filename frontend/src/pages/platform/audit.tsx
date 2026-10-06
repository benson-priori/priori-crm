/**
 * Settings > Audit trail, for the platform operator (issue #62, ADR-0011).
 *
 * Audited actions across every organisation, newest first. Administration
 * only -- never tenant business records.
 */

import { AuditPanel } from "./AuditPanel";

export default function PlatformAuditPage() {
  return <AuditPanel />;
}
