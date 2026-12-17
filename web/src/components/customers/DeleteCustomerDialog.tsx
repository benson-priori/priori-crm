import { useState } from "react";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { Radio } from "@/components/ui/Inputs";
import { Fieldset } from "@/components/ui/Field";
import { ErrorState, LoadingState } from "@/components/ui/States";
import { useAction } from "@/hooks/useAction";
import { useResource } from "@/hooks/useResource";
import { errorMessage } from "@/lib/errors";
import { useOrganisation } from "@/providers/organisation-context";
import { deleteCustomer, getDeleteCheck } from "@/services/customers";

/**
 * Deletes a customer after the API said what that means. One with documents
 * only leaves the lists; one without can also be removed for good.
 */
export function DeleteCustomerDialog({
  customer: { id, name },
  onClose,
  onDeleted,
}: {
  customer: { id: string; name: string };
  onClose: () => void;
  onDeleted: () => void;
}) {
  const { can } = useOrganisation();
  const check = useResource(`customers/${id}/delete-check`, (signal) =>
    getDeleteCheck(id, signal)
  );
  const { busy, act } = useAction();
  const [forGood, setForGood] = useState(false);
  const found = check.data;

  const remove = async () => {
    const done = await act(
      id,
      () =>
        deleteCustomer(id, {
          forGood,
          force: Boolean(found?.warnings?.length),
        }),
      `${name} is deleted.`
    );
    if (done) onDeleted();
  };

  return (
    <Dialog
      title={`Delete ${name}?`}
      onClose={onClose}
      busy={Boolean(busy)}
      footer={
        found && (
          <DialogActions
            confirmLabel={forGood ? "Delete for good" : "Delete"}
            variant="danger"
            onCancel={onClose}
            onConfirm={() => void remove()}
            pending={Boolean(busy)}
          />
        )
      }
    >
      {found ? (
        <>
          {Boolean(found.warnings?.length) && (
            <ul className="flex list-disc flex-col gap-1 rounded-button bg-warn-bg py-2.5 ps-7 pe-3 text-sm text-warn">
              {found.warnings?.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}
          {found.can_hard_delete && can({ role: "manager" }) ? (
            <Fieldset legend="How">
              <div className="flex flex-col gap-3">
                <Radio
                  name="how"
                  checked={!forGood}
                  onChange={() => setForGood(false)}
                  label="Take them out of the lists"
                  hint="Their record is kept."
                />
                <Radio
                  name="how"
                  checked={forGood}
                  onChange={() => setForGood(true)}
                  label="Delete for good"
                  hint="Nothing is kept. This cannot be undone."
                />
              </div>
            </Fieldset>
          ) : (
            <p>
              They leave the lists and cannot be put on anything new. Their
              quotes, invoices and payments stay, and still count.
            </p>
          )}
        </>
      ) : check.error ? (
        <ErrorState
          message={errorMessage(check.error)}
          onRetry={check.reload}
        />
      ) : (
        <LoadingState />
      )}
    </Dialog>
  );
}
