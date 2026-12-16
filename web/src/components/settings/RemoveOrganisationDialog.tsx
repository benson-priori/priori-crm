import { useState } from "react";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { Input } from "@/components/ui/Inputs";
import { FormError } from "@/components/ui/States";
import { errorMessage, isCancelled } from "@/lib/errors";
import { removeOrganisation } from "@/services/owner";

/** The name has to be typed, because it ends the organisation for everyone in it. */
export function RemoveOrganisationDialog({
  id,
  name,
  onClose,
  onRemoved,
}: {
  id: string;
  name: string;
  onClose: () => void;
  onRemoved: () => void;
}) {
  const [typed, setTyped] = useState("");
  const [tried, setTried] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string>();
  const matches = typed.trim().toLowerCase() === name.trim().toLowerCase();

  const remove = async () => {
    setTried(true);
    if (!matches) return;
    setPending(true);
    setError(undefined);
    try {
      await removeOrganisation(id);
      onRemoved();
    } catch (reason) {
      setPending(false);
      if (!isCancelled(reason)) setError(errorMessage(reason));
    }
  };

  return (
    <Dialog
      title={`Remove ${name}?`}
      onClose={onClose}
      busy={pending}
      onSubmit={(event) => {
        event.preventDefault();
        void remove();
      }}
      footer={
        <DialogActions
          confirmLabel="Remove organisation"
          variant="danger"
          onCancel={onClose}
          pending={pending}
        />
      }
    >
      <ul className="flex list-disc flex-col gap-1.5 ps-4.5">
        <li>Nobody can open it any more, you included. It leaves everyone&apos;s list.</li>
        <li>
          Its customers, invoices and other records are kept, not deleted.
        </li>
        <li>You cannot undo this. Only the platform operator can bring it back.</li>
      </ul>
      <Field
        label={`Type ${name} to confirm`}
        error={tried && !matches ? "This is not the organisation's name." : undefined}
      >
        {(control) => (
          <Input
            {...control}
            value={typed}
            autoComplete="off"
            onChange={(event) => setTyped(event.target.value)}
          />
        )}
      </Field>
      <FormError message={error} />
    </Dialog>
  );
}
