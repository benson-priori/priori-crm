import { Mail, ShieldCheck, Trash2, UserCheck, UserPlus, UserX } from "lucide-react";
import { useState } from "react";

import { InviteDialog } from "@/components/settings/InviteDialog";
import { RoleDialog } from "@/components/settings/RoleDialog";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { DateText } from "@/components/ui/Figures";
import { ActionMenu, type MenuItems } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { errorMessage, isCancelled } from "@/lib/errors";
import { ROLE_LABELS } from "@/lib/roles";
import type { StatusLook } from "@/lib/statuses";
import { useConfirm, useToast } from "@/providers/feedback-context";
import {
  getMembers,
  removeMember,
  resendInvitation,
  updateMember,
  type Member,
} from "@/services/members";

const STATUSES: Record<Member["status"], StatusLook> = {
  invited: { label: "Invited", tone: "info" },
  active: { label: "Active", tone: "ok" },
  deactivated: { label: "Deactivated", tone: "neutral" },
};

const nameOf = ({ firstName, lastName }: Member) => `${firstName} ${lastName}`;

type Open = { invite: true } | { roleOf: Member };

export default function MembersPage() {
  const members = useResource("organisation/members", getMembers);
  const confirm = useConfirm();
  const toast = useToast();
  const [busy, setBusy] = useState<string>();
  const [open, setOpen] = useState<Open>();

  const replace = (member: Member) =>
    members.setData(
      (members.data ?? []).map((item) =>
        item.userId === member.userId ? member : item
      )
    );

  /** The API refuses what would lock someone out, and says why. */
  const act = async (
    member: Member,
    action: () => Promise<Member | undefined>,
    done: string
  ) => {
    setBusy(member.userId);
    try {
      const next = await action();
      if (next) replace(next);
      else members.reload();
      toast.success(done);
    } catch (error) {
      if (!isCancelled(error)) toast.error(errorMessage(error));
    } finally {
      setBusy(undefined);
    }
  };

  const deactivate = async (member: Member) => {
    const yes = await confirm({
      title: `Deactivate ${nameOf(member)}?`,
      body: "They are signed out at once and cannot sign in here until you reactivate them. What they made stays.",
      confirmLabel: "Deactivate",
      danger: true,
    });
    if (!yes) return;
    await act(
      member,
      () => updateMember(member.userId, { status: "deactivated" }),
      `${nameOf(member)} is deactivated.`
    );
  };

  const remove = async (member: Member) => {
    const yes = await confirm({
      title: `Remove ${nameOf(member)}?`,
      body: "They can no longer open this organisation. Their account, their other organisations and what they made here stay.",
      confirmLabel: "Remove",
      danger: true,
    });
    if (!yes) return;
    await act(
      member,
      () => removeMember(member.userId),
      `${nameOf(member)} is removed.`
    );
  };

  const actions = (member: Member): MenuItems => [
    member.status === "invited" && {
      label: "Send the invitation again",
      icon: Mail,
      onSelect: () =>
        void act(
          member,
          () => resendInvitation(member.userId),
          `A new invitation is on its way to ${member.email}.`
        ),
    },
    member.status !== "deactivated" && {
      label: "Change role",
      icon: ShieldCheck,
      onSelect: () => setOpen({ roleOf: member }),
    },
    member.status === "deactivated"
      ? {
          label: "Reactivate",
          icon: UserCheck,
          onSelect: () =>
            void act(
              member,
              () => updateMember(member.userId, { status: "active" }),
              `${nameOf(member)} can sign in again.`
            ),
        }
      : {
          label: "Deactivate",
          icon: UserX,
          onSelect: () => void deactivate(member),
        },
    { separator: true },
    {
      label: "Remove",
      icon: Trash2,
      danger: true,
      onSelect: () => void remove(member),
    },
  ];

  return (
    <>
      <PageHeader
        title="Members"
        description="The people in this organisation, and what they may do"
        actions={
          <Button
            variant="primary"
            icon={UserPlus}
            onClick={() => setOpen({ invite: true })}
          >
            Invite someone
          </Button>
        }
      />
      <ResourceView resource={members}>
        {(people) => (
          <DataTable
            label="Members"
            rows={people}
            rowKey={({ userId }) => userId}
            columns={[
              {
                key: "name",
                header: "Name",
                cell: (member) => (
                  <span className="min-w-0">
                    {nameOf(member)}
                    {member.isYou && (
                      <span className="font-normal text-muted"> (you)</span>
                    )}
                    <span className="block text-xs font-normal break-all text-muted">
                      {member.email}
                    </span>
                  </span>
                ),
              },
              {
                key: "role",
                header: "Role",
                cell: ({ role }) => ROLE_LABELS[role],
              },
              {
                key: "status",
                header: "Status",
                cell: ({ status }) => {
                  const { label, tone } = STATUSES[status];
                  return <Badge tone={tone}>{label}</Badge>;
                },
              },
              {
                key: "joined",
                header: "Since",
                cell: ({ joinedAt }) => <DateText value={joinedAt} />,
              },
            ]}
            // Nobody changes themselves, so an admin cannot lock themselves out.
            actions={(member) =>
              !member.isYou &&
              busy !== member.userId && (
                <ActionMenu
                  label={`Actions for ${nameOf(member)}`}
                  items={actions(member)}
                />
              )
            }
          />
        )}
      </ResourceView>
      {open && "invite" in open && (
        <InviteDialog
          onClose={() => setOpen(undefined)}
          onInvited={(member) => {
            setOpen(undefined);
            members.reload();
            toast.success(`An invitation is on its way to ${member.email}.`);
          }}
        />
      )}
      {open && "roleOf" in open && (
        <RoleDialog
          member={open.roleOf}
          onClose={() => setOpen(undefined)}
          onSaved={(member) => {
            setOpen(undefined);
            replace(member);
            toast.success(`${nameOf(member)} is now ${ROLE_LABELS[member.role].toLowerCase()}.`);
          }}
        />
      )}
    </>
  );
}
