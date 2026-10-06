/**
 * Settings > Organisations, for the platform operator (issue #62, ADR-0011).
 *
 * List, create, edit, suspend / reactivate, and each organisation's module
 * entitlements, which open from its row. The operator holds no organisation
 * and no business data, so nothing here calls an organisation-scoped
 * endpoint.
 */

import { OrganisationsPanel } from "./OrganisationsPanel";

export default function PlatformOrganisationsPage() {
  return <OrganisationsPanel />;
}
