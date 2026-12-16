import { useCallback, useEffect, useRef, useState } from "react";

import { isCancelled } from "@/lib/errors";

export interface Resource<T> {
  /** The answer for the current key, or undefined until it arrives. */
  data: T | undefined;
  error: unknown;
  /** Nothing to show yet for this key. */
  loading: boolean;
  /** Showing data while a newer answer is on its way. */
  refreshing: boolean;
  /** Load again, keeping what is on screen until the answer comes. */
  reload: () => void;
  /** Show a record a save returned, without loading it again. */
  setData: (data: T) => void;
}

interface Result<T> {
  key: string | null;
  version: number;
  data: T | undefined;
  error: unknown;
}

/**
 * Load something and keep it in step with `key`.
 *
 * `key` names what is loaded, usually the path and its query; `null` loads
 * nothing. When it changes or the page closes, the old request is cancelled
 * and its answer ignored, so an answer can never land on the wrong record.
 * `load` gets a signal to pass on to the API call.
 */
export function useResource<T>(
  key: string | null,
  load: (signal: AbortSignal) => Promise<T>
): Resource<T> {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<Result<T>>({
    key: null,
    version: 0,
    data: undefined,
    error: null,
  });

  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  });

  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    const { signal } = controller;
    loadRef.current(signal).then(
      (data) => {
        if (!signal.aborted) setResult({ key, version, data, error: null });
      },
      (error: unknown) => {
        if (signal.aborted || isCancelled(error)) return;
        setResult((previous) => ({
          key,
          version,
          data: previous.key === key ? previous.data : undefined,
          error,
        }));
      }
    );
    return () => controller.abort();
  }, [key, version]);

  const current = key !== null && result.key === key;
  return {
    data: current ? result.data : undefined,
    error: current ? result.error : null,
    loading: key !== null && !current,
    refreshing: current && result.version !== version,
    reload: useCallback(() => setVersion((v) => v + 1), []),
    setData: useCallback(
      // For the key the caller is showing, even if the page has moved on.
      (data: T) =>
        setResult((previous) =>
          previous.key === key ? { ...previous, data, error: null } : previous
        ),
      [key]
    ),
  };
}
