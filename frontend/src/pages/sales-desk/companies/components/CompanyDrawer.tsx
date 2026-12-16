/**
 * A company: who to call, the billing profiles of the customer it is linked to
 * (one per currency it is billed in), and its deals. Editing a profile marks it
 * out of sync until it is pushed again.
 */

import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { Drawer, DrawerSection, MicroLabel } from "@/components/ui/Drawer";
import { Input } from "@/components/ui/Input";
import { Label } from "@/components/ui/Label";
import { Select } from "@/components/ui/Select";
import { SyncPill } from "@/components/ui/SyncPill";
import { cn, formatDate } from "@/lib/utils";
import {
    PAYMENT_TERMS,
    TAX_TREATMENTS,
    formatDeskMoneyCompact,
    taxTreatmentLabel,
    type BillingCurrency,
    type BillingProfilePatch,
    type CompanyBillingProfile,
    type CompanyDetail,
    type PipelineDeal,
} from "@/services/salesDeskApi";

interface CompanyDrawerProps {
    detail: CompanyDetail;
    onClose: () => void;
    /** Persist a terms change. Clears the profile's sync flag server-side. */
    onEditProfile: (
        profile: CompanyBillingProfile,
        patch: BillingProfilePatch
    ) => Promise<void>;
    /** Push one profile to accounting. */
    onSyncProfile: (currency: BillingCurrency) => Promise<void>;
}

/** One labelled fact in the contact grid. */
function Fact({ label, value }: Readonly<{ label: string; value: string }>) {
    return (
        <div className="min-w-0">
            <MicroLabel>{label}</MicroLabel>
            <p className="pt-0.5 text-xs wrap-break-word text-sd-ink">{value}</p>
        </div>
    );
}

function DealCard({ deal }: Readonly<{ deal: PipelineDeal }>) {
    return (
        <div className="rounded-xl bg-sd-surface p-3">
            <div className="flex items-start justify-between gap-2">
                <p className="text-xs font-semibold text-sd-ink">{deal.name}</p>
                <span className="shrink-0 text-xs font-bold text-sd-ink">
                    {formatDeskMoneyCompact(deal.value, deal.billing_currency)}/yr
                </span>
            </div>
            <p className="pt-1 text-dense-sm text-sd-muted">
                {deal.stage_label}
                {deal.close_reason && ` · ${deal.close_reason}`}
            </p>
        </div>
    );
}

function ProfileEditor({
    profiles,
    onEditProfile,
    onSyncProfile,
}: Readonly<
    { profiles: CompanyBillingProfile[] } & Pick<
        CompanyDrawerProps,
        "onEditProfile" | "onSyncProfile"
    >
>) {
    const [currency, setCurrency] = useState(
        (profiles.find((entry) => entry.is_default) ?? profiles[0]).currency
    );
    const [error, setError] = useState<string | null>(null);
    const [isSaving, setIsSaving] = useState(false);
    const profile = profiles.find((entry) => entry.currency === currency) ?? profiles[0];

    const run = async (action: () => Promise<void>) => {
        setIsSaving(true);
        setError(null);
        try {
            await action();
        } catch (err) {
            setError(err instanceof Error ? err.message : "Could not save that.");
        } finally {
            setIsSaving(false);
        }
    };

    const commitCreditLimit = (draft: string) => {
        const creditLimit = Number(draft);
        if (!Number.isFinite(creditLimit) || creditLimit < 0) {
            setError("Credit limit must be a positive number.");
            return;
        }
        if (profile.credit_limit === creditLimit) return;
        void run(() => onEditProfile(profile, { credit_limit: creditLimit }));
    };

    return (
        <>
            <div role="tablist" aria-label="Billing profile currency" className="flex gap-2">
                {profiles.map((entry) => (
                    <button
                        key={entry.currency}
                        role="tab"
                        type="button"
                        aria-selected={entry.currency === currency}
                        onClick={() => {
                            setCurrency(entry.currency);
                            setError(null);
                        }}
                        className={cn(
                            "flex flex-1 items-center justify-center gap-2 rounded-xl border px-3 py-2 text-xs font-semibold transition-colors",
                            entry.currency === currency
                                ? "border-priori-purple bg-sd-brand-bg text-priori-purple"
                                : "border-sd-border text-sd-ink hover:bg-sd-surface"
                        )}
                    >
                        {entry.currency} profile
                    </button>
                ))}
            </div>

            <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-dense-md font-bold text-sd-ink">
                    {profile.code}
                </span>
                <SyncPill synced={profile.synced} />
            </div>

            <div className="flex flex-col gap-2">
                <Label htmlFor="profile-terms">Payment terms</Label>
                <Select
                    id="profile-terms"
                    value={profile.terms}
                    disabled={isSaving}
                    onChange={(event) =>
                        void run(() => onEditProfile(profile, { terms: event.target.value }))
                    }
                    options={PAYMENT_TERMS.map((term) => ({ value: term, label: term }))}
                />
            </div>

            <div className="flex flex-col gap-2">
                <Label htmlFor="profile-tax">Tax treatment</Label>
                <Select
                    id="profile-tax"
                    value={profile.tax}
                    disabled={isSaving}
                    onChange={(event) =>
                        void run(() => onEditProfile(profile, { tax: event.target.value }))
                    }
                    options={TAX_TREATMENTS.map((tax) => ({
                        value: tax,
                        label: taxTreatmentLabel(tax),
                    }))}
                />
            </div>

            <div className="flex flex-col gap-2">
                <Label htmlFor="profile-credit">Credit limit ({currency})</Label>
                <Input
                    // Remounted per profile and version, so it shows what is saved.
                    key={`${profile.code}-${profile.version}`}
                    id="profile-credit"
                    type="number"
                    inputMode="decimal"
                    min={0}
                    defaultValue={String(profile.credit_limit)}
                    onBlur={(event) => commitCreditLimit(event.target.value)}
                />
            </div>

            {error && (
                <p role="alert" className="text-dense-sm text-sd-danger">
                    {error}
                </p>
            )}
            <p className="text-dense-sm text-sd-muted" role="note">
                Editing a profile marks it out of sync until you push it again.
            </p>
            <Button
                variant="primary"
                loading={isSaving}
                disabled={profile.synced}
                onClick={() => void run(() => onSyncProfile(currency))}
            >
                Sync {currency} profile
            </Button>
        </>
    );
}

export function CompanyDrawer({
    detail,
    onClose,
    onEditProfile,
    onSyncProfile,
}: Readonly<CompanyDrawerProps>) {
    const { company, profiles, deals } = detail;

    return (
        <Drawer
            label={company.name}
            onClose={onClose}
            header={
                <>
                    <h2 className="text-dense-md font-semibold text-sd-ink">{company.name}</h2>
                    <p className="pt-0.5 text-dense-sm text-sd-muted">
                        {company.industry && `${company.industry} · `}added{" "}
                        {formatDate(company.registered_on)}
                    </p>
                    <p className="pt-2 text-xs text-sd-ink">Owner: {company.owner_name}</p>
                </>
            }
        >
            <DrawerSection>
                <div className="grid grid-cols-2 gap-4">
                    <Fact label="Contact" value={company.contact || "—"} />
                    <Fact label="Email" value={company.email || "—"} />
                    <Fact label="Phone" value={company.phone || "—"} />
                    <Fact label="Tenant" value={company.tenant ?? "—"} />
                </div>
            </DrawerSection>

            <DrawerSection label="Billing profiles">
                {profiles.length > 0 ? (
                    <ProfileEditor
                        profiles={profiles}
                        onEditProfile={onEditProfile}
                        onSyncProfile={onSyncProfile}
                    />
                ) : (
                    <p className="text-dense-sm text-sd-muted">
                        {company.customer_id
                            ? "No billing profile yet."
                            : "Not a customer yet."}
                    </p>
                )}
            </DrawerSection>

            <DrawerSection label="Deals">
                <div className="flex flex-col gap-2">
                    {deals.length === 0 ? (
                        <p className="text-dense-sm text-sd-muted">No deals yet.</p>
                    ) : (
                        deals.map((deal) => <DealCard key={deal.id} deal={deal} />)
                    )}
                </div>
            </DrawerSection>
        </Drawer>
    );
}
