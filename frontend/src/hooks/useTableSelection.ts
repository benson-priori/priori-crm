import { useCallback, useMemo, useState } from "react";

export interface BulkActionResult {
    succeeded: number;
    failed: number;
    error?: string;
}

interface UseTableSelectionOptions<T> {
    rows: readonly T[];
    /** Must be referentially stable — define it outside the component or memoize it. */
    rowKey: (item: T) => string;
}

export interface UseTableSelectionReturn<T> {
    selectedKeys: ReadonlySet<string>;
    setSelectedKeys: (keys: Set<string>) => void;
    selectedRows: T[];
    /** Rows actually actionable now: selected AND present in `rows`. */
    selectedCount: number;
    clear: () => void;
    /**
     * Applies `action` to every selected row, one at a time, and resolves
     * with the tally. Failures never abort the run: a bulk delete of ten
     * rows where one is no longer deletable still removes the other nine,
     * and the caller reports what did not go through.
     */
    runBulk: (action: (item: T) => Promise<unknown>) => Promise<BulkActionResult>;
    isRunning: boolean;
}

/**
 * Selection state for a paginated table, keyed by row id.
 *
 * Keys outlive the rows they point at, so a selection survives a refetch
 * and stays addressable across pages; `selectedRows` only ever resolves
 * the keys present in the current page's `rows`.
 */
export function useTableSelection<T>({
    rows,
    rowKey,
}: UseTableSelectionOptions<T>): UseTableSelectionReturn<T> {
    const [selectedKeys, setSelectedKeys] = useState<ReadonlySet<string>>(
        () => new Set()
    );
    const [isRunning, setIsRunning] = useState(false);

    const selectedRows = useMemo(
        () => rows.filter((row) => selectedKeys.has(rowKey(row))),
        [rows, selectedKeys, rowKey]
    );

    const clear = useCallback(() => setSelectedKeys(new Set()), []);

    const runBulk = useCallback(
        async (action: (item: T) => Promise<unknown>): Promise<BulkActionResult> => {
            setIsRunning(true);
            let succeeded = 0;
            let failed = 0;
            let error: string | undefined;

            try {
                for (const row of selectedRows) {
                    try {
                        await action(row);
                        succeeded += 1;
                    } catch (err) {
                        failed += 1;
                        error ??= err instanceof Error ? err.message : String(err);
                    }
                }
            } finally {
                setIsRunning(false);
            }

            if (failed === 0) clear();
            return { succeeded, failed, error };
        },
        [selectedRows, clear]
    );

    return {
        selectedKeys,
        setSelectedKeys,
        selectedRows,
        selectedCount: selectedRows.length,
        clear,
        runBulk,
        isRunning,
    };
}

/**
 * One-line outcome for a finished bulk run, or null when everything
 * succeeded and there is nothing worth interrupting the user with.
 */
export function bulkResultMessage(
    result: BulkActionResult,
    noun: string
): string | null {
    if (result.failed === 0) return null;
    const plural = result.succeeded === 1 ? "" : "s";
    return `${result.succeeded} ${noun}${plural} succeeded, ${result.failed} failed.`;
}
