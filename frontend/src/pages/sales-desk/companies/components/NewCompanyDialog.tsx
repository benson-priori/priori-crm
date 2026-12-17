/**
 * NewCompanyDialog
 *
 * Adds a company to the Sales Desk. It is a prospect, not a customer.
 */

import { useEffect, useState } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { InlineSelect } from "@/components/ui/InlineSelect";
import { Input } from "@/components/ui/Input";
import { KenyanPhoneInput } from "@/components/ui/KenyanPhoneInput";
import { Label } from "@/components/ui/Label";
import { useSalesReps } from "@/hooks/useSalesReps";
import { toInternationalKenyanPhone, toLocalKenyanDigits } from "@/lib/utils";
import {
    BILLING_CURRENCIES,
    INDUSTRIES,
    createCompany,
    type BillingCurrency,
    type CompanyRow,
} from "@/services/salesDeskApi";

interface NewCompanyDialogProps {
    isOpen: boolean;
    onClose: () => void;
    /**
     * Handed the new company, so a caller that opened this to fill a
     * field (the deal dialog's company picker) can select it straight away.
     * Callers that only need to refresh a list can ignore the argument.
     */
    onCreated: (company: CompanyRow) => void;
}

const EMPTY_FORM = {
    name: "",
    industry: INDUSTRIES[0] as string,
    contact: "",
    email: "",
    phone: "",
    tenant: "",
    currency: "USD" as BillingCurrency,
    ownerId: "",
};

export function NewCompanyDialog({
    isOpen,
    onClose,
    onCreated,
}: Readonly<NewCompanyDialogProps>) {
    const { reps } = useSalesReps();
    const [form, setForm] = useState({ ...EMPTY_FORM, ownerId: reps[0]?.id ?? "" });
    const [error, setError] = useState<string | null>(null);
    const [isSaving, setIsSaving] = useState(false);

    // The roster arrives after first paint, so the default owner is applied
    // when it lands rather than read during render.
    useEffect(() => {
        const first = reps[0]?.id;
        if (first) setForm((previous) => (previous.ownerId ? previous : { ...previous, ownerId: first }));
    }, [reps]);

    const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) =>
        setForm((previous) => ({ ...previous, [key]: value }));

    const close = () => {
        setForm({ ...EMPTY_FORM, ownerId: reps[0]?.id ?? "" });
        setError(null);
        onClose();
    };

    const submit = async () => {
        setIsSaving(true);
        setError(null);
        try {
            // The service is the authority on what a valid company is.
            const company = await createCompany(form);
            setForm({ ...EMPTY_FORM, ownerId: reps[0]?.id ?? "" });
            onCreated(company);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Could not add that company.");
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <Dialog
            isOpen={isOpen}
            onClose={close}
            title="New company"
            size="lg"
            description="Only the name is needed. The company becomes a customer when it buys."
            confirmLabel="Add company"
            onConfirm={() => void submit()}
            isLoading={isSaving}
        >
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                    <Label htmlFor="company-name">Company name</Label>
                    <Input
                        wrapperClassName="h-control"
                        id="company-name"
                        value={form.name}
                        onChange={(event) => set("name", event.target.value)}
                        placeholder="Baraka Logistics"
                        autoComplete="organization"
                        required
                    />
                </div>

                <InlineSelect
                    id="company-industry"
                    label="Industry"
                    value={form.industry}
                    onChange={(value) => set("industry", value as typeof form.industry)}
                    options={INDUSTRIES.map((industry) => ({ value: industry, label: industry }))}
                />

                <InlineSelect
                    id="company-owner"
                    label="Owner"
                    value={form.ownerId}
                    onChange={(value) => set("ownerId", value)}
                    options={reps.map((rep) => ({ value: rep.id, label: rep.name }))}
                />

                <div>
                    <Label htmlFor="company-contact">Contact person</Label>
                    <Input
                        wrapperClassName="h-control"
                        id="company-contact"
                        value={form.contact}
                        onChange={(event) => set("contact", event.target.value)}
                        placeholder="Alice Wanjiru"
                        autoComplete="name"
                    />
                </div>

                <div>
                    <Label htmlFor="company-email">Email</Label>
                    <Input
                        wrapperClassName="h-control"
                        id="company-email"
                        type="email"
                        value={form.email}
                        onChange={(event) => set("email", event.target.value)}
                        placeholder="alice@baraka.co.ke"
                        autoComplete="email"
                    />
                </div>

                <div>
                    <Label htmlFor="company-phone">Phone</Label>
                    {/*
                     * The desk registers Kenyan companies, and the field
                     * already advertised a `+254` number, so it stores that
                     * shape and formats as it is typed.
                     */}
                    <KenyanPhoneInput
                        id="company-phone"
                        value={toLocalKenyanDigits(form.phone)}
                        onChange={(local) => set("phone", toInternationalKenyanPhone(local))}
                    />
                </div>

                <InlineSelect
                    id="company-currency"
                    label="Currency of its deals"
                    value={form.currency}
                    onChange={(value) =>
                        set("currency", value as BillingCurrency)
                    }
                    options={BILLING_CURRENCIES.map((currency) => ({
                        value: currency,
                        label: currency,
                    }))}
                />

                <div className="sm:col-span-2">
                    <Label htmlFor="company-tenant">Microsoft tenant (optional)</Label>
                    <Input
                        wrapperClassName="h-control"
                        id="company-tenant"
                        value={form.tenant}
                        onChange={(event) => set("tenant", event.target.value)}
                        placeholder="barakalogistics.onmicrosoft.com"
                        className="font-mono"
                    />
                </div>

                {error && (
                    <p role="alert" className="text-sm text-red-600 sm:col-span-2">
                        {error}
                    </p>
                )}
            </div>
        </Dialog>
    );
}
