import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { RoleField } from "@/components/settings/RoleField";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { FormError } from "@/components/ui/States";
import { submitWith } from "@/lib/forms";
import { inviteSchema } from "@/lib/settings/schemas";
import { updateMember, type Member } from "@/services/members";

const schema = inviteSchema.pick({ role: true });

export function RoleDialog({
  member,
  onClose,
  onSaved,
}: {
  member: Member;
  onClose: () => void;
  onSaved: (member: Member) => void;
}) {
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { role: member.role },
  });
  const { errors, isSubmitting } = form.formState;
  const submit = submitWith(form, async ({ role }) =>
    onSaved(await updateMember(member.userId, { role }))
  );
  return (
    <Dialog
      title={`Role of ${member.firstName} ${member.lastName}`}
      onClose={onClose}
      onSubmit={(event) => void submit(event)}
      busy={isSubmitting}
      footer={
        <DialogActions
          confirmLabel="Save role"
          onCancel={onClose}
          pending={isSubmitting}
        />
      }
    >
      <RoleField form={form} />
      <FormError message={errors.root?.message} />
    </Dialog>
  );
}
