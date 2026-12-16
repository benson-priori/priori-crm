import { Building2, ChevronsUpDown } from "lucide-react";
import { useState } from "react";

import { Avatar } from "@/components/ui/Avatar";
import { Menu } from "@/components/ui/Menu";
import { Spinner } from "@/components/ui/Spinner";
import { DISCARD_CHANGES, hasUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { errorMessage, isCancelled } from "@/lib/errors";
import { ROLE_LABELS, toRole } from "@/lib/roles";
import { SECTIONS } from "@/lib/sections";
import { useAuth } from "@/providers/auth-context";
import { useConfirm, useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { useOwnerProfile } from "@/providers/owner-profile-context";

/** The organisation at the top of the menu, and moving to another one. */
export function OrganisationMenu({ area }: { area: string }) {
  const { context, can } = useOrganisation();
  const { switchTo } = useAuth();
  const confirm = useConfirm();
  const toast = useToast();
  const [switching, setSwitching] = useState(false);
  const { organisation, organisations } = context;

  const move = async (id: string) => {
    if (id === organisation.id || switching) return;
    if (hasUnsavedChanges() && !(await confirm(DISCARD_CHANGES))) return;
    setSwitching(true);
    try {
      // Every page is replaced once it has moved, this one included.
      await switchTo(id);
    } catch (error) {
      setSwitching(false);
      if (!isCancelled(error)) toast.error(errorMessage(error));
    }
  };

  const brand = (
    <>
      {organisation.hasLogo ? (
        <OrganisationLogo name={organisation.displayName} />
      ) : (
        <Avatar square name={organisation.displayName} />
      )}
      <span className="min-w-0 flex-1 text-start">
        <span className="block truncate font-heading text-md font-semibold text-white">
          {organisation.displayName}
        </span>
        <span className="block text-xs text-plum-muted">{area}</span>
      </span>
    </>
  );
  const box = "mb-4 flex w-full items-center gap-2.5 rounded-[10px] px-2.5 py-2";

  const manage = can(SECTIONS.organisations);
  if (organisations.length < 2 && !manage) {
    return <div className={box}>{brand}</div>;
  }
  return (
    <Menu
      label="Organisations"
      className={`${box} hover:bg-white/6 focus-visible:outline-accent-glow`}
      items={[
        { heading: "Your organisations" },
        ...organisations.map(({ id, name, role }) => ({
          label: name,
          detail: ROLE_LABELS[toRole(role)],
          checked: id === organisation.id,
          onSelect: () => void move(id),
        })),
        manage && { separator: true },
        manage && {
          label: "Manage organisations",
          icon: Building2,
          to: SECTIONS.organisations.path,
        },
      ]}
    >
      {brand}
      {switching ? (
        <Spinner />
      ) : (
        <ChevronsUpDown
          size={14}
          aria-hidden
          className="shrink-0 text-plum-muted"
        />
      )}
      <span className="sr-only">, switch organisation</span>
    </Menu>
  );
}

function OrganisationLogo({ name }: { name: string }) {
  const { logoUrl } = useOwnerProfile();
  return <Avatar square name={name} src={logoUrl} />;
}
