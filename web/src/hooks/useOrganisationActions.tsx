import { History, Pencil, Power, PowerOff } from "lucide-react";
import { useState } from "react";

import { RenameOrganisationDialog } from "@/components/platform/OrganisationDialogs";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { OPERATOR_HISTORY } from "@/lib/platform";
import { pageAt } from "@/lib/query";
import { useConfirm, useToast } from "@/providers/feedback-context";
import {
  updatePlatformOrganisation,
  type PlatformOrganisation,
} from "@/services/platform";

/** What an operator can do with an organisation, in the list and on its page. */
export function useOrganisationActions(onChanged: () => void) {
  const confirm = useConfirm();
  const toast = useToast();
  const { busy, act } = useAction();
  const [renaming, setRenaming] = useState<PlatformOrganisation>();

  const suspend = async ({ id, fullName }: PlatformOrganisation) => {
    const yes = await confirm({
      title: `Suspend ${fullName}?`,
      body: "Nobody in it can open it until you reactivate it. Its records are kept.",
      confirmLabel: "Suspend",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      id,
      () => updatePlatformOrganisation(id, { status: "suspended" }),
      `${fullName} is suspended.`
    );
    if (done) onChanged();
  };

  const reopen = async ({ id, fullName, status }: PlatformOrganisation) => {
    const word = reopenWord(status);
    const yes = await confirm({
      title: `${word} ${fullName}?`,
      body: "The people in it can open it again, with everything as it was.",
      confirmLabel: word,
    });
    if (!yes) return;
    const done = await act(
      id,
      () => updatePlatformOrganisation(id, { status: "active" }),
      `${fullName} is active.`
    );
    if (done) onChanged();
  };

  const items = (organisation: PlatformOrganisation): MenuItems => [
    {
      label: "Rename",
      icon: Pencil,
      onSelect: () => setRenaming(organisation),
    },
    {
      label: "History",
      icon: History,
      to: pageAt(OPERATOR_HISTORY, { organisation: organisation.id }),
    },
    { separator: true },
    organisation.status === "active"
      ? {
          label: "Suspend",
          icon: PowerOff,
          danger: true,
          disabled: Boolean(busy),
          onSelect: () => void suspend(organisation),
        }
      : {
          label: reopenWord(organisation.status),
          icon: Power,
          disabled: Boolean(busy),
          onSelect: () => void reopen(organisation),
        },
  ];

  const dialogs = renaming && (
    <RenameOrganisationDialog
      organisation={renaming}
      onClose={() => setRenaming(undefined)}
      onSaved={({ fullName }) => {
        setRenaming(undefined);
        toast.success(`${fullName} is saved.`);
        onChanged();
      }}
    />
  );
  return { items, dialogs };
}

/** An organisation its own admin removed is brought back, not reactivated. */
const reopenWord = (status: string) =>
  status === "removed" ? "Bring back" : "Reactivate";
