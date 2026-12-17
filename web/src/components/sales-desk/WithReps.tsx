import type { ReactNode } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { ResourceView } from "@/components/ui/States";
import { useReps } from "@/hooks/useReps";

export type Reps = ReturnType<typeof useReps>;

/** A dialog whose form starts with who owns the record, once they are known. */
export function WithReps({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: (reps: Reps) => ReactNode;
}) {
  const reps = useReps();
  if (reps.loaded.data) return children(reps);
  return (
    <Dialog title={title} wide onClose={onClose}>
      <ResourceView resource={reps.loaded}>{() => null}</ResourceView>
    </Dialog>
  );
}
