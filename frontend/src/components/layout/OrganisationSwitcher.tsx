/**
 * OrganisationSwitcher — moves the session to another of the person's
 * organisations (ADR-0015).
 *
 * Hidden for someone who belongs to one organisation. Switching remounts
 * every page, so a form with unsaved changes asks first.
 */

import { Building2, Check, ChevronDown } from "lucide-react";
import { useState } from "react";

import { Dropdown, type DropdownItem } from "@/components/ui/Dropdown";
import { useOrganisation } from "@/hooks/organisation-context";
import { useConfirm } from "@/hooks/useConfirm";
import { hasUnsavedChanges } from "@/lib/unsaved-changes";
import { ICON } from "./sidebar-styles";

const ROLE_LABELS: Record<string, string> = {
  admin: "Admin",
  manager: "Manager",
  member: "Member",
};

export function OrganisationSwitcher() {
  const { context, switchTo } = useOrganisation();
  const { showConfirm, ConfirmDialog } = useConfirm();
  const [switching, setSwitching] = useState(false);

  const organisations = context?.organisations ?? [];
  if (!context || organisations.length <= 1) return null;

  const move = async (organisationId: string) => {
    setSwitching(true);
    try {
      await switchTo(organisationId);
    } finally {
      setSwitching(false);
    }
  };

  const choose = (organisationId: string, name: string) => {
    if (!hasUnsavedChanges()) {
      void move(organisationId);
      return;
    }
    showConfirm({
      title: "Leave without saving?",
      description: `You have changes that are not saved. Moving to ${name} discards them.`,
      confirmLabel: "Discard and switch",
      variant: "danger",
      onConfirm: () => move(organisationId),
    });
  };

  const items: DropdownItem[] = organisations.map((organisation) => ({
    key: organisation.id,
    label: `${organisation.name} · ${ROLE_LABELS[organisation.role] ?? organisation.role}`,
    icon: organisation.current ? (
      <Check className={ICON} aria-hidden="true" />
    ) : (
      <Building2 className={ICON} aria-hidden="true" />
    ),
    onClick: () => {
      if (!organisation.current) choose(organisation.id, organisation.name);
    },
  }));

  return (
    <>
      <Dropdown
        disabled={switching}
        panelClassName="min-w-64 flex flex-col gap-1"
        items={items}
        /*
         * Names the button itself. An aria-label on the trigger span below
         * would be dropped: a plain span has no role, so nothing exposes it,
         * and the button would announce as just the organisation name --
         * never that activating it switches organisation.
         */
        triggerLabel={`Organisation: ${context.organisation.displayName}. Switch organisation`}
        header={
          <p className="border-b border-gray-100 px-3 py-2.5 text-xs font-semibold text-gray-600">
            Your organisations
          </p>
        }
        trigger={
          <span className="flex max-w-56 items-center gap-2 rounded-full border border-gray-200 bg-white py-1.5 pr-2 pl-3 text-sm font-semibold text-content-primary hover:bg-black/5 transition-colors">
            <Building2 size={16} className="shrink-0 text-priori-purple" aria-hidden="true" />
            <span className="truncate">{context.organisation.displayName}</span>
            <ChevronDown size={16} className="shrink-0 text-gray-500" aria-hidden="true" />
          </span>
        }
      />
      {ConfirmDialog}
    </>
  );
}
