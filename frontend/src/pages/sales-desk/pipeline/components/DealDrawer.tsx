/**
 * The deal's working surface: what it is worth, where it stands, what happened,
 * and the actions that move it on. Moving to the future pipeline and logging
 * need a note; losing a deal needs a reason.
 */

import { ArrowRight } from "lucide-react";
import { useState } from "react";

import { ICON } from "@/components/layout/sidebar-styles";
import { Avatar } from "@/components/ui/Avatar";
import { Button } from "@/components/ui/Button";
import { Drawer, DrawerSection } from "@/components/ui/Drawer";
import { InlineSelect } from "@/components/ui/InlineSelect";
import { SyncPill } from "@/components/ui/SyncPill";
import { formatDate } from "@/lib/utils";
import {
    LOST_REASONS,
    formatDeskMoneyCompact,
    taxTreatmentLabel,
    type DealDetail,
    type DealStageKey,
} from "@/services/salesDeskApi";

interface DealDrawerProps {
    detail: DealDetail;
    stages: Array<{ key: DealStageKey; label: string }>;
    onClose: () => void;
    onLogActivity: (note: string) => Promise<void>;
    onMove: (stage: DealStageKey) => Promise<void>;
    onCloseDeal: (
        outcome: "won" | "lost",
        reason: string | null,
        note: string
    ) => Promise<void>;
    onReopen: () => Promise<void>;
    onMoveToFuture: (note: string) => Promise<void>;
}

function StatTile({ value, label }: Readonly<{ value: string; label: string }>) {
    return (
        <div className="rounded-xl border border-sd-border bg-gray-50 px-3 py-2">
            <p className="text-dense-md font-bold text-sd-ink">{value}</p>
            <p className="pt-0.5 text-dense-sm leading-tight text-sd-muted">{label}</p>
        </div>
    );
}

export function DealDrawer({
    detail,
    stages,
    onClose,
    onLogActivity,
    onMove,
    onCloseDeal,
    onReopen,
    onMoveToFuture,
}: Readonly<DealDrawerProps>) {
    const { deal, history, billing_profile: profile } = detail;

    const [note, setNote] = useState("");
    const [isLosing, setIsLosing] = useState(false);
    const [reason, setReason] = useState("");
    const [error, setError] = useState<string | null>(null);
    const [isSaving, setIsSaving] = useState(false);

    const run = async (action: () => Promise<void>) => {
        setIsSaving(true);
        setError(null);
        try {
            await action();
            setNote("");
            setIsLosing(false);
            setReason("");
        } catch (err) {
            setError(err instanceof Error ? err.message : "Could not save that.");
        } finally {
            setIsSaving(false);
        }
    };

    const runWithNote = (action: () => Promise<void>) => {
        if (!note.trim()) {
            setError("Write a short note first.");
            return;
        }
        void run(action);
    };

    return (
        <Drawer
            label={`${deal.company_name} deal`}
            onClose={onClose}
            header={
                <div className="flex items-start gap-3">
                    <Avatar
                        name={deal.owner_name}
                        initials={deal.owner_initials}
                        color={deal.owner_color}
                        size={36}
                    />
                    <div className="min-w-0">
                        <h2 className="text-dense-md font-semibold text-sd-ink">
                            {deal.company_name}
                        </h2>
                        <p className="pt-0.5 text-dense-sm leading-relaxed text-sd-muted">
                            {deal.deal_number} · {deal.name}
                        </p>
                        <p className="text-dense-sm text-sd-muted">Owned by {deal.owner_name}</p>
                    </div>
                </div>
            }
        >
            <DrawerSection>
                <div className="grid grid-cols-3 gap-2">
                    <StatTile
                        value={formatDeskMoneyCompact(deal.value, deal.billing_currency)}
                        label={`Annual value · ${deal.billing_currency}`}
                    />
                    <StatTile
                        value={deal.expected_close ? formatDate(deal.expected_close) : "Not set"}
                        label="Expected close"
                    />
                    <StatTile value={`${deal.idle_days}d`} label="Since last activity" />
                </div>
                {deal.follow_up && (
                    <p className={deal.follow_up.overdue ? "text-xs text-sd-danger" : "text-xs text-sd-ink"}>
                        Next: {deal.follow_up.type} on {formatDate(deal.follow_up.date)}
                        {deal.follow_up.note && ` · ${deal.follow_up.note}`}
                    </p>
                )}
                {profile ? (
                    <div className="flex flex-wrap items-center gap-x-1 text-dense-sm text-sd-muted">
                        Billing to{" "}
                        <span className="font-mono font-semibold text-sd-ink">{profile.code}</span>{" "}
                        · {profile.terms} · {taxTreatmentLabel(profile.tax)} ·{" "}
                        <SyncPill synced={profile.synced} className="text-dense-sm" />
                    </div>
                ) : (
                    <p className="text-dense-sm text-sd-muted">
                        No billing profile in {deal.billing_currency} yet.
                    </p>
                )}
            </DrawerSection>

            {deal.status === "open" ? (
                <DrawerSection className="gap-3">
                    <InlineSelect
                        id="deal-stage"
                        label="Stage"
                        value={deal.stage}
                        disabled={isSaving}
                        onChange={(stage) => void run(() => onMove(stage as DealStageKey))}
                        options={stages.map((stage) => ({ value: stage.key, label: stage.label }))}
                    />
                    <label htmlFor="deal-note" className="text-[14px] font-semibold text-sd-muted">
                        Note
                    </label>
                    <textarea
                        id="deal-note"
                        rows={3}
                        value={note}
                        onChange={(event) => setNote(event.target.value)}
                        placeholder="What happened?"
                        className="w-full resize-y rounded-xl border border-sd-border px-3 py-2 text-xs text-sd-ink placeholder:text-sd-muted"
                    />
                    {error && (
                        <p role="alert" className="text-dense-sm text-sd-danger">
                            {error}
                        </p>
                    )}
                    {isLosing ? (
                        <>
                            <InlineSelect
                                id="close-reason"
                                label="Why was this deal lost?"
                                placeholder="Select a reason…"
                                value={reason}
                                onChange={setReason}
                                options={LOST_REASONS.map((option) => ({
                                    value: option,
                                    label: option,
                                }))}
                            />
                            <div className="flex items-center gap-2">
                                <Button
                                    variant="danger"
                                    loading={isSaving}
                                    disabled={!reason}
                                    onClick={() => void run(() => onCloseDeal("lost", reason, note))}
                                >
                                    Mark as lost
                                </Button>
                                <Button
                                    variant="outline-secondary"
                                    disabled={isSaving}
                                    onClick={() => setIsLosing(false)}
                                >
                                    Cancel
                                </Button>
                            </div>
                        </>
                    ) : (
                        <>
                            <Button
                                variant="primary"
                                loading={isSaving}
                                onClick={() => runWithNote(() => onLogActivity(note))}
                            >
                                Log activity
                            </Button>
                            <div className="flex items-center gap-2">
                                <Button
                                    variant="outline-success"
                                    className="flex-1"
                                    disabled={isSaving}
                                    onClick={() => void run(() => onCloseDeal("won", null, note))}
                                >
                                    Close · Won
                                </Button>
                                <Button
                                    variant="outline-danger"
                                    className="flex-1"
                                    disabled={isSaving}
                                    onClick={() => {
                                        setIsLosing(true);
                                        setError(null);
                                    }}
                                >
                                    Close · Lost
                                </Button>
                            </div>
                            <Button
                                variant="link"
                                disabled={isSaving}
                                className="self-center px-0"
                                onClick={() => runWithNote(() => onMoveToFuture(note))}
                            >
                                Move to future pipeline <ArrowRight className={ICON} />
                            </Button>
                        </>
                    )}
                </DrawerSection>
            ) : (
                <DrawerSection>
                    <p className="text-xs font-semibold text-sd-ink">
                        {deal.stage_label}
                        {deal.close_reason && ` · ${deal.close_reason}`}
                    </p>
                    {error && (
                        <p role="alert" className="text-dense-sm text-sd-danger">
                            {error}
                        </p>
                    )}
                    {deal.status !== "parked" && (
                        <Button
                            variant="outline-secondary"
                            loading={isSaving}
                            onClick={() => void run(onReopen)}
                        >
                            Reopen deal
                        </Button>
                    )}
                </DrawerSection>
            )}

            <DrawerSection label="History">
                <ul className="flex flex-col gap-3">
                    {history.map((record) => (
                        <li key={record.id}>
                            <p className="text-dense-sm text-sd-muted">
                                <span className="font-semibold text-sd-ink">{record.stage}</span> ·{" "}
                                {formatDate(record.logged_on, "table")}
                                {record.author && ` · ${record.author}`}
                            </p>
                            <p className="text-xs leading-relaxed text-sd-ink">{record.note}</p>
                        </li>
                    ))}
                </ul>
            </DrawerSection>
        </Drawer>
    );
}
