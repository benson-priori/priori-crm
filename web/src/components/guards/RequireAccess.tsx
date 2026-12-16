import { Lock, PowerOff } from "lucide-react";
import { Outlet, useOutletContext } from "react-router-dom";

import { ButtonLink } from "@/components/ui/Button";
import { PageTitle } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";
import { ROLE_LABELS } from "@/lib/roles";
import { HOME, SECTIONS, type Section } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

/**
 * Around the routes of a section. It saves someone a page full of refusals;
 * the API is what keeps the data from them.
 */
export function RequireAccess({ section }: { section: Section }) {
  const { can, context } = useOrganisation();
  // Handed on, so a tab of a record still gets the record.
  const outer = useOutletContext();
  if (can(section)) return <Outlet context={outer} />;

  const { modules = [], role = "member" } = section;
  const label =
    section === SECTIONS.desk ? SECTIONS.salesDesk.label : section.label;
  const allowed = can({ role });
  return (
    <>
      <PageTitle>{label}</PageTitle>
      <h1 className="sr-only">{label}</h1>
      <div className="rounded-card bg-surface shadow-card">
        <EmptyState
          icon={allowed ? PowerOff : Lock}
          title={
            allowed
              ? `${label} is switched off`
              : `You don't have access to ${label}`
          }
          message={
            allowed && modules.length > 0
              ? `${context.organisation.displayName} does not have this. Ask an admin of your organisation if you need it.`
              : `It is open to people with the ${ROLE_LABELS[role]} role${role === "admin" ? "" : " or higher"}. Ask an admin if you need it.`
          }
          action={<ButtonLink to={HOME}>Go to the dashboard</ButtonLink>}
        />
      </div>
    </>
  );
}
