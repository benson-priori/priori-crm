/**
 * Settings › Members — who belongs to this organisation, and with what role.
 *
 * Admin only (the API enforces it too). Invite people by email: they get a
 * link to set their password and appear as Invited until they do. Change a
 * member's role, deactivate them (they are signed out at once) or bring
 * them back, and resend a pending invitation. Nobody can change themselves,
 * and the organisation always keeps an active admin.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { Mail, UserPlus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";

import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/LoadingState";
import { Select } from "@/components/ui/Select";
import { Table, type Column } from "@/components/ui/Table";
import { useConfirm } from "@/hooks/useConfirm";
import { applyFieldErrors } from "@/hooks/useSettingsSection";
import { formatDate } from "@/lib/utils";
import {
  getMembers,
  inviteMember,
  resendInvitation,
  updateMember,
  type Member,
  type MemberRole,
} from "@/services/settingsApi";
import { inviteSchema, type InviteFormData } from "@/validations/settingsSchema";

const ROLE_LABELS: Record<MemberRole, string> = {
  admin: "Admin",
  manager: "Manager",
  member: "Member",
};

const ROLE_HINTS: Record<MemberRole, string> = {
  admin: "Everything, including members, branding and settings.",
  manager: "Financial and destructive actions, and most settings.",
  member: "Day-to-day work: create and edit records.",
};

const STATUS_STYLES: Record<Member["status"], string> = {
  invited: "bg-amber-50 text-amber-700",
  active: "bg-green-50 text-green-700",
  deactivated: "bg-gray-100 text-gray-500",
};

const STATUS_LABELS: Record<Member["status"], string> = {
  invited: "Invited",
  active: "Active",
  deactivated: "Deactivated",
};

export default function MembersSettingsPage() {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [roles, setRoles] = useState<MemberRole[]>(["admin", "manager", "member"]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [inviting, setInviting] = useState(false);
  const { showConfirm, ConfirmDialog } = useConfirm();

  const load = useCallback(async () => {
    try {
      const list = await getMembers();
      setMembers(list.members);
      setRoles(list.roles);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Members could not be loaded.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const replace = (member: Member) =>
    setMembers((prev) => prev?.map((m) => (m.userId === member.userId ? member : m)) ?? prev);

  const act = async (userId: string, action: () => Promise<Member>, message: string) => {
    setBusy(userId);
    setError(null);
    setNotice(null);
    try {
      replace(await action());
      setNotice(message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The change could not be saved.");
    } finally {
      setBusy(null);
    }
  };

  if (!members && !error) return <LoadingState message="Loading members..." />;

  const columns: Column<Member>[] = [
    {
      key: "name",
      header: "Name",
      render: (m) => (
        <div className="flex flex-col">
          <span className="font-medium text-gray-900">
            {m.firstName} {m.lastName}
            {m.isYou && <span className="ml-2 text-xs font-normal text-gray-500">(you)</span>}
          </span>
          <span className="text-xs text-gray-500">{m.email}</span>
        </div>
      ),
    },
    {
      key: "role",
      header: "Role",
      render: (m) =>
        m.isYou || m.status === "deactivated" ? (
          <span>{ROLE_LABELS[m.role]}</span>
        ) : (
          <select
            aria-label={`Role for ${m.firstName} ${m.lastName}`}
            value={m.role}
            disabled={busy === m.userId}
            onChange={(e) => {
              const role = e.target.value as MemberRole;
              void act(
                m.userId,
                () => updateMember(m.userId, { role }),
                `${m.firstName} is now ${ROLE_LABELS[role].toLowerCase()}.`
              );
            }}
            className="h-9 rounded-lg border border-gray-300 bg-white px-2 text-sm outline-none focus:border-priori-purple"
          >
            {roles.map((role) => (
              <option key={role} value={role}>
                {ROLE_LABELS[role]}
              </option>
            ))}
          </select>
        ),
    },
    {
      key: "status",
      header: "Status",
      render: (m) => (
        <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLES[m.status]}`}>
          {STATUS_LABELS[m.status]}
        </span>
      ),
    },
    {
      key: "since",
      header: "Member since",
      render: (m) => formatDate(m.joinedAt),
    },
    {
      key: "actions",
      header: "",
      className: "text-right",
      render: (m) =>
        m.isYou ? null : (
          <div className="flex justify-end gap-2">
            {m.status === "invited" && (
              <Button
                variant="outline-secondary"
                size="sm"
                disabled={busy === m.userId}
                onClick={() =>
                  void act(m.userId, () => resendInvitation(m.userId), `A new invitation is on its way to ${m.email}.`)
                }
              >
                <Mail size={14} /> Resend
              </Button>
            )}
            {m.status === "deactivated" ? (
              <Button
                variant="outline-secondary"
                size="sm"
                disabled={busy === m.userId}
                onClick={() =>
                  void act(
                    m.userId,
                    () => updateMember(m.userId, { status: "active" }),
                    `${m.firstName} can sign in again.`
                  )
                }
              >
                Reactivate
              </Button>
            ) : (
              <Button
                variant="outline-secondary"
                size="sm"
                disabled={busy === m.userId}
                onClick={() =>
                  showConfirm({
                    title: `Deactivate ${m.firstName} ${m.lastName}?`,
                    description:
                      "They are signed out at once and cannot sign in until reactivated. Their records stay.",
                    confirmLabel: "Deactivate",
                    variant: "danger",
                    onConfirm: () =>
                      act(
                        m.userId,
                        () => updateMember(m.userId, { status: "deactivated" }),
                        `${m.firstName} has been deactivated.`
                      ),
                  })
                }
              >
                Deactivate
              </Button>
            )}
          </div>
        ),
    },
  ];

  return (
    <div className="max-w-5xl flex flex-col gap-4">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">Members</h2>
          <p className="text-sm text-gray-500">
            People in your organisation and their roles. Deactivated members keep their records.
          </p>
        </div>
        <Button variant="primary" onClick={() => setInviting(true)}>
          <UserPlus size={18} /> Invite someone
        </Button>
      </div>

      {error && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>
      )}
      {notice && !error && (
        <p className="rounded-lg border border-green-200 bg-green-50 px-4 py-3 text-sm text-green-800">{notice}</p>
      )}

      {members && (
        <Table
          columns={columns}
          data={members}
          rowKey={(m) => m.userId}
          emptyMessage="No members yet."
        />
      )}

      <InviteDialog
        isOpen={inviting}
        roles={roles}
        onClose={() => setInviting(false)}
        onInvited={(member) => {
          setMembers((prev) => [...(prev ?? []), member]);
          setNotice(`Invitation sent to ${member.email}.`);
          setInviting(false);
        }}
      />
      {ConfirmDialog}
    </div>
  );
}

function InviteDialog({
  isOpen,
  roles,
  onClose,
  onInvited,
}: Readonly<{
  isOpen: boolean;
  roles: MemberRole[];
  onClose: () => void;
  onInvited: (member: Member) => void;
}>) {
  const [error, setError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    control,
    setError: setFieldError,
    formState: { errors, isSubmitting },
  } = useForm<InviteFormData>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: "", firstName: "", lastName: "", role: "member" },
  });
  const role = useWatch({ control, name: "role" });

  const close = () => {
    reset();
    setError(null);
    onClose();
  };

  const submit = handleSubmit(async (data) => {
    setError(null);
    try {
      const member = await inviteMember(data);
      reset();
      onInvited(member);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, ["email", "firstName", "lastName", "role"]));
    }
  });

  return (
    <Dialog
      isOpen={isOpen}
      onClose={close}
      title="Invite someone"
      description="They get an email with a link to set their password. The link lasts 7 days."
      confirmLabel="Send invitation"
      onConfirm={() => void submit()}
      isLoading={isSubmitting}
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <Input {...register("email")} type="email" placeholder="name@example.com" error={errors.email?.message} />
        <div className="grid grid-cols-2 gap-3">
          <Input {...register("firstName")} placeholder="First name" error={errors.firstName?.message} />
          <Input {...register("lastName")} placeholder="Last name" error={errors.lastName?.message} />
        </div>
        <Controller
          control={control}
          name="role"
          render={({ field }) => (
            <Select
              {...field}
              options={roles.map((r) => ({ value: r, label: ROLE_LABELS[r] }))}
              error={errors.role?.message}
            />
          )}
        />
        <p className="text-xs text-gray-500">{ROLE_HINTS[role]}</p>
        {error && <p className="text-sm text-red-700">{error}</p>}
      </form>
    </Dialog>
  );
}
