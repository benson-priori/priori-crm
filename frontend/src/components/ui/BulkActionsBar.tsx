import { X } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";
import { Button } from "./Button";

export interface BulkAction {
    key: string;
    label: string;
    icon?: ReactNode;
    variant?: "outline" | "outline-danger" | "outline-secondary";
    onClick: () => void;
    /** Disable when the selection contains a row the action cannot apply to. */
    disabled?: boolean;
    /** Shown on hover to explain why a disabled action is unavailable. */
    title?: string;
}

interface BulkActionsBarProps {
    selectedCount: number;
    actions: BulkAction[];
    onClear: () => void;
    isRunning?: boolean;
    /** Singular noun for the selected rows, e.g. "invoice". */
    noun?: string;
    className?: string;
}

/**
 * Toolbar shown above a table once rows are selected. Table-agnostic:
 * any list passes its own actions and noun.
 */
export function BulkActionsBar({
    selectedCount,
    actions,
    onClear,
    isRunning = false,
    noun = "item",
    className,
}: Readonly<BulkActionsBarProps>) {
    if (selectedCount === 0) return null;

    return (
        <div
            className={cn(
                "flex flex-wrap items-center gap-3 rounded-xl border border-purple-25 bg-purple-25/40 px-4 py-2.5",
                className
            )}
        >
            <span className="text-sm font-semibold text-priori-purple">
                {selectedCount} {noun}
                {selectedCount === 1 ? "" : "s"} selected
            </span>

            <div className="flex flex-wrap items-center gap-2">
                {actions.map((action) => (
                    <Button
                        key={action.key}
                        size="sm"
                        variant={action.variant ?? "outline-secondary"}
                        onClick={action.onClick}
                        disabled={action.disabled || isRunning}
                        title={action.title}
                    >
                        {action.icon} {action.label}
                    </Button>
                ))}
            </div>

            <button
                type="button"
                onClick={onClear}
                disabled={isRunning}
                className="ml-auto inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700 disabled:opacity-50"
            >
                <X size={14} /> Clear
            </button>
        </div>
    );
}
