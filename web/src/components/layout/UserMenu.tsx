import { ChevronsUpDown, LogOut } from "lucide-react";

import { Avatar } from "@/components/ui/Avatar";
import { Menu } from "@/components/ui/Menu";
import { useAvatarUrl } from "@/hooks/useContextImages";
import { DISCARD_CHANGES, hasUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { ROLE_LABELS } from "@/lib/roles";
import { SECTIONS } from "@/lib/sections";
import { signOut } from "@/lib/session";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";

export function UserMenu() {
  const { context, role } = useOrganisation();
  const confirm = useConfirm();
  const avatarUrl = useAvatarUrl();
  const { email, firstName, lastName } = context.user;
  const name = `${firstName} ${lastName}`.trim() || email;

  const leave = async () => {
    if (hasUnsavedChanges() && !(await confirm(DISCARD_CHANGES))) return;
    signOut();
  };
  return (
    <Menu
      label="Your account"
      className="flex w-full items-center gap-2.5 rounded-[10px] px-2 py-1.5 hover:bg-white/6 focus-visible:outline-accent-glow"
      items={[
        { heading: email },
        {
          label: SECTIONS.preferences.label,
          icon: SECTIONS.preferences.icon,
          to: SECTIONS.preferences.path,
        },
        { separator: true },
        { label: "Sign out", icon: LogOut, onSelect: () => void leave() },
      ]}
    >
      <Avatar name={name} src={avatarUrl} />
      <span className="min-w-0 flex-1 text-start">
        <span className="block truncate text-sm font-medium text-white">
          {name}
        </span>
        <span className="block text-xs text-plum-muted">
          {ROLE_LABELS[role]}
        </span>
      </span>
      <ChevronsUpDown
        size={14}
        aria-hidden
        className="shrink-0 text-plum-muted"
      />
      <span className="sr-only">, account menu</span>
    </Menu>
  );
}
