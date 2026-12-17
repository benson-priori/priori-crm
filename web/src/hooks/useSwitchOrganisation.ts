import { useState } from "react";

import { DISCARD_CHANGES, hasUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { errorMessage, isCancelled } from "@/lib/errors";
import { useAuth } from "@/providers/auth-context";
import { useConfirm, useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";

/** Move to another organisation, after asking about unsaved changes. */
export function useSwitchOrganisation() {
  const { context } = useOrganisation();
  const { switchTo } = useAuth();
  const confirm = useConfirm();
  const toast = useToast();
  const [switching, setSwitching] = useState(false);

  const move = async (id: string, path?: string) => {
    if (id === context.organisation.id || switching) return;
    if (hasUnsavedChanges() && !(await confirm(DISCARD_CHANGES))) return;
    setSwitching(true);
    try {
      // Every page is replaced once it has moved, this one included.
      await switchTo(id, path);
    } catch (error) {
      setSwitching(false);
      if (!isCancelled(error)) toast.error(errorMessage(error));
    }
  };
  return { move, switching };
}
