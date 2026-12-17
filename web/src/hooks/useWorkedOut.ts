import { useState } from "react";

import { useDebounced } from "@/hooks/useDebounced";
import { useResource } from "@/hooks/useResource";

export interface WorkedOut<Asked, Answer> {
  /** The last answer, and what it was the answer to. */
  shown: { asked: Asked; answer: Answer } | undefined;
  /** What is shown is being worked out again. */
  stale: boolean;
  error: unknown;
}

/**
 * What the API makes of something that is being typed. The last answer stays
 * until the next one comes. Null when there is nothing to ask yet.
 */
export function useWorkedOut<Asked, Answer>(
  asked: Asked | null,
  ask: (asked: Asked, signal: AbortSignal) => Promise<Answer>
): WorkedOut<Asked, Answer> {
  const typed = asked && JSON.stringify(asked);
  const key = useDebounced(typed);
  const resource = useResource(typed && key, (signal) =>
    ask(JSON.parse(key ?? "") as Asked, signal)
  );
  const [shown, setShown] = useState<{ asked: Asked; answer: Answer }>();
  if (resource.data && key && shown?.answer !== resource.data) {
    setShown({ asked: JSON.parse(key) as Asked, answer: resource.data });
  }
  return {
    shown: asked && !resource.error ? shown : undefined,
    stale: typed !== key || resource.loading,
    error: resource.error,
  };
}
