/** Opens a deal with a company, at the first stage. */

import { useEffect, useState } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { InlineSelect } from "@/components/ui/InlineSelect";
import { Input } from "@/components/ui/Input";
import { Label } from "@/components/ui/Label";
import { useSalesReps } from "@/hooks/useSalesReps";
import {
    BILLING_CURRENCIES,
    createDeal,
    getCompanyList,
    type BillingCurrency,
    type CompanyRow,
} from "@/services/salesDeskApi";
import { NewCompanyDialog } from "../../companies/components/NewCompanyDialog";

interface AddDealDialogProps {
    isOpen: boolean;
    onClose: () => void;
    onCreated: () => void;
}

const EMPTY_FORM = {
    companyId: "",
    ownerId: "",
    name: "",
    value: "",
    currency: "USD" as BillingCurrency,
    expectedClose: "",
};

export function AddDealDialog({ isOpen, onClose, onCreated }: Readonly<AddDealDialogProps>) {
    const { reps } = useSalesReps();
    const [companies, setCompanies] = useState<CompanyRow[]>([]);
    const [form, setForm] = useState(EMPTY_FORM);
    const [error, setError] = useState<string | null>(null);
    const [isSaving, setIsSaving] = useState(false);
    const [isCreatingCompany, setIsCreatingCompany] = useState(false);

    const set = <K extends keyof typeof EMPTY_FORM>(key: K, value: (typeof EMPTY_FORM)[K]) =>
        setForm((previous) => ({ ...previous, [key]: value }));

    // Re-read on each open, so a company added elsewhere can be picked.
    useEffect(() => {
        if (!isOpen) return;
        let active = true;
        getCompanyList()
            .then((rows) => {
                if (active) setCompanies(rows);
            })
            .catch(() => {
                if (active) setError("Could not load the companies list.");
            });
        return () => {
            active = false;
        };
    }, [isOpen]);

    /** The deal starts with the company's owner and currency; both can change. */
    const pickCompany = (company: CompanyRow | undefined) => {
        if (!company) return;
        setForm((previous) => ({
            ...previous,
            companyId: company.id,
            ownerId: company.owner_id || previous.ownerId,
            currency: company.currency,
        }));
    };

    const close = () => {
        setForm(EMPTY_FORM);
        setError(null);
        onClose();
    };

    const validate = (): string | null => {
        if (!form.companyId) return "Pick the company this deal is for.";
        if (!form.ownerId) return "Pick the rep who owns this deal.";
        if (!form.name.trim()) return "Say what is being sold.";
        if (form.value.trim() === "" || !(Number(form.value) >= 0))
            return "Enter the annual value of the deal.";
        if (!form.expectedClose) return "Enter when the deal should close.";
        return null;
    };

    const submit = async () => {
        const invalid = validate();
        if (invalid) {
            setError(invalid);
            return;
        }
        setIsSaving(true);
        setError(null);
        try {
            await createDeal({ ...form, name: form.name.trim(), value: Number(form.value) });
            setForm(EMPTY_FORM);
            onCreated();
        } catch (err) {
            setError(err instanceof Error ? err.message : "Could not open that deal.");
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <Dialog
            isOpen={isOpen}
            onClose={close}
            title="Add a deal"
            size="lg"
            confirmLabel="Add deal"
            onConfirm={() => void submit()}
            isLoading={isSaving}
        >
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                    <InlineSelect
                        id="deal-company"
                        label="Company"
                        placeholder="Pick a company"
                        searchable
                        value={form.companyId}
                        onChange={(value) =>
                            pickCompany(companies.find((row) => row.id === value))
                        }
                        onAddNew={() => setIsCreatingCompany(true)}
                        addNewLabel="Add New Company"
                        options={companies.map((row) => ({ value: row.id, label: row.name }))}
                    />
                </div>

                <div className="sm:col-span-2">
                    <Label htmlFor="deal-name">What is being sold</Label>
                    <Input
                        wrapperClassName="h-control"
                        id="deal-name"
                        value={form.name}
                        onChange={(event) => set("name", event.target.value)}
                        placeholder="Microsoft 365 Business Premium for 60 people"
                    />
                </div>

                <InlineSelect
                    id="deal-owner"
                    label="Owner"
                    placeholder="Pick a rep"
                    value={form.ownerId}
                    onChange={(value) => set("ownerId", value)}
                    options={reps.map((rep) => ({ value: rep.id, label: rep.name }))}
                />

                <div>
                    <Label htmlFor="deal-close">Expected close</Label>
                    <Input
                        wrapperClassName="h-control"
                        id="deal-close"
                        type="date"
                        value={form.expectedClose}
                        onChange={(event) => set("expectedClose", event.target.value)}
                    />
                </div>

                <InlineSelect
                    id="deal-currency"
                    label="Currency"
                    value={form.currency}
                    onChange={(value) => set("currency", value as BillingCurrency)}
                    // The company's own currency may be one this list does not know.
                    options={[...new Set([form.currency, ...BILLING_CURRENCIES])].map(
                        (currency) => ({ value: currency, label: currency })
                    )}
                />

                <div>
                    <Label htmlFor="deal-value">Annual value (ARR)</Label>
                    <Input
                        wrapperClassName="h-control"
                        id="deal-value"
                        type="number"
                        inputMode="decimal"
                        min={0}
                        value={form.value}
                        onChange={(event) => set("value", event.target.value)}
                        placeholder="21120"
                    />
                </div>

                {error && (
                    <p role="alert" className="text-sm text-red-600 sm:col-span-2">
                        {error}
                    </p>
                )}
            </div>

            <NewCompanyDialog
                isOpen={isCreatingCompany}
                onClose={() => setIsCreatingCompany(false)}
                onCreated={(created) => {
                    setCompanies((previous) => [created, ...previous]);
                    pickCompany(created);
                    setIsCreatingCompany(false);
                }}
            />
        </Dialog>
    );
}
