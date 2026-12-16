import { useCallback, useEffect, useRef } from "react";
import { useBlocker } from "react-router-dom";

import { useConfirm } from "@/providers/feedback-context";

const dirtyForms = new Set<symbol>();

/** For actions that replace every page, such as switching organisation. */
export const hasUnsavedChanges = (): boolean => dirtyForms.size > 0;

export const DISCARD_CHANGES = {
  title: "Leave without saving?",
  body: "Your changes have not been saved.",
  confirmLabel: "Leave page",
  cancelLabel: "Keep editing",
  danger: true,
};

const warn = (event: BeforeUnloadEvent) => event.preventDefault();

/**
 * Ask before the changes of a form are lost: on a link, Back, closing the
 * tab, switching organisation or signing out. `dirty` is the form's own.
 *
 * Call the function it returns once a save worked, right before moving to
 * another page: the form still counts as changed until it renders again.
 */
export function useUnsavedChanges(dirty: boolean): () => void {
  const confirm = useConfirm();
  const saved = useRef(false);

  useEffect(() => {
    saved.current = false;
    if (!dirty) return;
    const form = Symbol("form");
    dirtyForms.add(form);
    window.addEventListener("beforeunload", warn);
    return () => {
      dirtyForms.delete(form);
      window.removeEventListener("beforeunload", warn);
    };
  }, [dirty]);

  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty &&
      !saved.current &&
      currentLocation.pathname !== nextLocation.pathname
  );
  useEffect(() => {
    if (blocker.state !== "blocked") return;
    void confirm(DISCARD_CHANGES).then((leave) =>
      leave ? blocker.proceed() : blocker.reset()
    );
  }, [blocker, confirm]);

  return useCallback(() => {
    saved.current = true;
  }, []);
}
