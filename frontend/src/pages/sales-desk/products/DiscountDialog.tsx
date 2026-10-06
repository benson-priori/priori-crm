/**
 * Annual billing discount dialog.
 *
 * One Sales Desk setting (`annualBillingDiscountPct`), saved through the
 * settings API so it also appears in Settings > History. Shape checks only;
 * the server owns the rule.
 */

import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { saveSettingsSection } from "@/services/settingsApi";
import { useState } from "react";

interface DiscountDialogProps {
    isOpen: boolean;
    onClose: () => void;
    /** Current discount, in percentage points. */
    currentPercent: number;
    onSaved: () => void;
}

const PERCENT = /^\d{1,2}(\.\d{1,2})?$/;

function validate(value: string): string | null {
    const text = value.trim();
    if (!PERCENT.test(text)) return "Enter a percentage from 0 up to 99.99, with at most 2 decimals";
    return null;
}

export function DiscountDialog({
    isOpen,
    onClose,
    currentPercent,
    onSaved,
}: Readonly<DiscountDialogProps>) {
    const [value, setValue] = useState(String(currentPercent));
    const [error, setError] = useState<string | null>(null);
    const [isSaving, setIsSaving] = useState(false);

    const handleSave = async () => {
        const problem = validate(value);
        if (problem) {
            setError(problem);
            return;
        }
        setIsSaving(true);
        setError(null);
        try {
            await saveSettingsSection("sales_desk", { annualBillingDiscountPct: value.trim() });
            onSaved();
            onClose();
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed to save the discount");
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <Dialog
            isOpen={isOpen}
            onClose={onClose}
            title="Annual billing discount"
            confirmLabel="Save"
            onConfirm={handleSave}
            isLoading={isSaving}
        >
            <label className="block text-sm font-semibold text-gray-900 mb-2" htmlFor="annual-discount">
                Discount off the monthly price when billed annually (%)
            </label>
            <Input
                id="annual-discount"
                value={value}
                inputMode="decimal"
                onChange={(event) => setValue(event.target.value)}
                error={error ?? undefined}
            />
        </Dialog>
    );
}
