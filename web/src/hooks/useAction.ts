import { useState } from "react";

import { errorMessage, isCancelled } from "@/lib/errors";
import { plural } from "@/lib/formats";
import { useToast } from "@/providers/feedback-context";

/**
 * Do something to a record outside a form, and say how it went. The API
 * refuses what is not allowed, and its reason is shown.
 */
export function useAction() {
  const toast = useToast();
  /** Which record something is being done to, or "all". */
  const [busy, setBusy] = useState<string>();

  /** The answer, or undefined when it was refused. */
  const act = async <T>(
    key: string,
    action: () => Promise<T>,
    done: string | ((answer: T) => string)
  ): Promise<{ answer: T } | undefined> => {
    setBusy(key);
    try {
      const answer = await action();
      const said = typeof done === "string" ? done : done(answer);
      if (said) toast.success(said);
      return { answer };
    } catch (error) {
      if (!isCancelled(error)) toast.error(errorMessage(error));
      return undefined;
    } finally {
      setBusy(undefined);
    }
  };

  /**
   * Do the same to several records, one after the other. One that is refused
   * does not stop the rest; how many were, and why, is said at the end.
   */
  const actOnAll = async <T>(
    rows: readonly T[],
    action: (row: T) => Promise<unknown>,
    words: { name: (row: T) => string; noun: string; done: string }
  ): Promise<void> => {
    setBusy("all");
    const refused: string[] = [];
    let done = 0;
    try {
      for (const row of rows) {
        try {
          await action(row);
          done += 1;
        } catch (error) {
          if (isCancelled(error)) return;
          refused.push(`${words.name(row)}: ${errorMessage(error)}`);
        }
      }
    } finally {
      setBusy(undefined);
    }
    if (done) toast.success(`${plural(done, words.noun)} ${words.done}.`);
    if (refused.length) {
      const more = refused.length > 3 ? ` And ${refused.length - 3} more.` : "";
      toast.error(
        `${plural(refused.length, words.noun)} not ${words.done}. ${refused.slice(0, 3).join(" ")}${more}`
      );
    }
  };

  return { busy, act, actOnAll };
}
