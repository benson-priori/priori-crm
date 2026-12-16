import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { RoleField } from "@/components/settings/RoleField";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { ApiError } from "@/lib/errors";
import { submitWith } from "@/lib/forms";
import type { Role } from "@/lib/roles";
import { inviteSchema } from "@/lib/settings/schemas";
import { inviteMember, type Member } from "@/services/members";

export function InviteDialog({
  onClose,
  onInvited,
}: {
  onClose: () => void;
  onInvited: (member: Member) => void;
}) {
  const form = useForm({
    resolver: zodResolver(inviteSchema),
    defaultValues: {
      email: "",
      firstName: "",
      lastName: "",
      role: "member" satisfies Role as Role,
    },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(form, async (values) => {
    onInvited(
      await inviteMember(values).catch((error: unknown) => {
        // Already a member.
        throw error instanceof ApiError && error.status === 409
          ? error.about("email")
          : error;
      })
    );
  });

  return (
    <Dialog
      title="Invite someone"
      onClose={onClose}
      onSubmit={(event) => void submit(event)}
      busy={isSubmitting}
      footer={
        <DialogActions
          confirmLabel="Send invitation"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <p>
        They get an email with a link to choose a password. The link works for 7
        days.
      </p>
      <FormField form={form} name="email" label="Email" required>
        {(control) => <Input {...control} type="email" autoComplete="off" />}
      </FormField>
      <FieldGrid>
        <FormField form={form} name="firstName" label="First name" required>
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
        <FormField form={form} name="lastName" label="Last name" required>
          {(control) => <Input {...control} autoComplete="off" />}
        </FormField>
      </FieldGrid>
      <RoleField form={form} />
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
