/**
 * Which open forms have changes that are not saved yet.
 *
 * A form registers while it is dirty (`useUnsavedChanges`). Moving to
 * another organisation remounts every page, so the switcher asks before it
 * would throw that work away; closing the tab asks too.
 */

import { useEffect, useState } from "react";

const dirtyForms = new Set<symbol>();

export function hasUnsavedChanges(): boolean {
  return dirtyForms.size > 0;
}

function warnBeforeUnload(event: BeforeUnloadEvent): void {
  if (dirtyForms.size > 0) event.preventDefault();
}

/** Register a form as having unsaved changes while `isDirty` holds. */
export function useUnsavedChanges(isDirty: boolean): void {
  useEffect(() => {
    if (!isDirty) return;
    const key = Symbol("unsaved-form");
    dirtyForms.add(key);
    window.addEventListener("beforeunload", warnBeforeUnload);
    return () => {
      dirtyForms.delete(key);
      if (dirtyForms.size === 0) window.removeEventListener("beforeunload", warnBeforeUnload);
    };
  }, [isDirty]);
}

/**
 * Register a form that keeps its fields in plain state: it counts as having
 * unsaved changes while `snapshot` (the fields a person types or picks)
 * differs from what it was when the form first rendered.
 */
export function useUnsavedWhenChanged(snapshot: unknown): void {
  const current = JSON.stringify(snapshot);
  const [initial] = useState(current);
  useUnsavedChanges(current !== initial);
}
