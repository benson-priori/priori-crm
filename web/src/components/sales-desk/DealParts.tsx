/** The parts of a deal, shared by its page and the panel beside the list. */
import { CalendarClock, Check, Hourglass, Star } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ActivityIcon } from "@/components/sales-desk/ActivityList";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Facts } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { Select, Options, Textarea } from "@/components/ui/Inputs";
import { useAction } from "@/hooks/useAction";
import type { DealActions } from "@/hooks/useDealActions";
import { usePageLink } from "@/hooks/usePageLink";
import { plural } from "@/lib/formats";
import { ACTIVITIES, LOGGED_TYPES } from "@/lib/sales-desk/activities";
import { dealLook } from "@/lib/sales-desk/deals";
import { SECTIONS } from "@/lib/sections";
import { logActivity, type Deal, type DealRow } from "@/services/deals";

export function DealBadge({ deal }: { deal: DealRow }) {
  const { label, tone } = dealLook(deal);
  return <Badge tone={tone}>{label}</Badge>;
}

/** What stands out about a deal, in words for who cannot see the colours. */
export function DealFlags({ deal }: { deal: DealRow }) {
  return (
    <>
      {deal.is_high_value && (
        <Badge tone="accent">
          <Star size={11} aria-hidden className="me-1" />
          High value
        </Badge>
      )}
      {deal.is_stalled && (
        <Badge tone="warn">
          <Hourglass size={11} aria-hidden className="me-1" />
          {plural(deal.idle_days, "day")} without activity
        </Badge>
      )}
    </>
  );
}

/** When it should close, or when it did and why. */
export function DealClose({ deal }: { deal: DealRow }) {
  if (deal.status === "won" || deal.status === "lost") {
    return (
      <>
        <DateText value={deal.closed_on} />
        {deal.close_reason && (
          <span className="block text-xs text-muted">{deal.close_reason}</span>
        )}
      </>
    );
  }
  if (deal.status === "parked") {
    return (
      <>
        <DateText value={deal.parked_until} />
        <span className="block text-xs text-muted">Waits until then</span>
      </>
    );
  }
  if (!deal.expected_close) return "—";
  return (
    <>
      <DateText value={deal.expected_close} />
      <span className="block">
        <DueText date={deal.expected_close} />
      </span>
    </>
  );
}

export function DealFacts({ deal }: { deal: Deal }) {
  const link = usePageLink();
  const company = link(SECTIONS.companies, undefined, `/${deal.company.id}`);
  const profile = deal.billing_profile;
  const open = deal.status === "open";
  return (
    <Facts
      facts={[
        {
          label: "Company",
          value: company ? (
            <Link to={company} className="text-accent hover:underline">
              {deal.company.name}
            </Link>
          ) : (
            deal.company.name
          ),
        },
        { label: "Contact", value: deal.company.contact },
        {
          label: "Value a year",
          value: <Money amount={deal.value} currency={deal.currency} />,
        },
        {
          label: "Chance of winning",
          value:
            open &&
            `${deal.probability}%${deal.probability_override === null ? "" : " (set on this deal)"}`,
        },
        {
          label: "Weighted",
          value: open && (
            <Money amount={deal.weighted_value} currency={deal.currency} />
          ),
        },
        {
          label:
            deal.status === "parked"
              ? "Parked until"
              : open
                ? "Expected close"
                : "Closed",
          value: <DealClose deal={deal} />,
        },
        { label: "Note", value: deal.close_note },
        { label: "Owner", value: deal.owner.name },
        {
          label: "Billed as",
          value: profile && (
            <>
              {profile.code}
              <span className="block text-xs text-muted">
                {profile.payment_terms} · {profile.tax_treatment}
              </span>
            </>
          ),
        },
        { label: "Added", value: <DateText value={deal.created_at} /> },
      ]}
    />
  );
}

/** What comes next on an open deal. */
export function NextFollowUp({
  deal,
  actions,
}: {
  deal: DealRow;
  actions: DealActions;
}) {
  const { follow_up: next } = deal;
  if (!next) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-muted">
        Nothing is planned.
        <Button
          size="sm"
          icon={CalendarClock}
          onClick={() => actions.plan(deal)}
        >
          Plan a follow-up
        </Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start gap-3 text-sm">
        <ActivityIcon type={next.type} />
        <div className="min-w-0">
          <p className="break-words text-head">
            {next.note ?? ACTIVITIES[next.type].label}
          </p>
          <p className="text-xs text-muted">
            {next.note && `${ACTIVITIES[next.type].label} · `}
            <DateText value={next.date} /> ·{" "}
            <DueText date={next.date} />
          </p>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="soft"
          icon={Check}
          onClick={() => actions.complete(deal)}
        >
          Done
        </Button>
        <Button size="sm" onClick={() => actions.plan(deal)}>
          Change
        </Button>
        <Button
          size="sm"
          variant="ghost"
          pending={actions.busy === deal.id}
          onClick={() => void actions.clear(deal)}
        >
          Remove
        </Button>
      </div>
    </div>
  );
}

/** Logs something that happened today in one go. */
export function QuickNote({
  deal,
  onSaved,
}: {
  deal: DealRow;
  onSaved: (deal: Deal) => void;
}) {
  const { busy, act } = useAction();
  const [note, setNote] = useState("");
  const [type, setType] = useState("note");
  const add = async () => {
    const done = await act(
      deal.id,
      () =>
        logActivity(deal.id, {
          type: LOGGED_TYPES.find(({ value }) => value === type)?.value ?? "note",
          note: note.trim(),
        }),
      "The activity is logged."
    );
    if (!done) return;
    setNote("");
    onSaved(done.answer);
  };
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (note.trim()) void add();
      }}
    >
      <Textarea
        aria-label="What happened"
        placeholder="Write a note, or how a call went"
        rows={2}
        maxLength={5000}
        value={note}
        onChange={(event) => setNote(event.target.value)}
      />
      <div className="flex justify-end gap-2">
        <Select
          aria-label="Type"
          value={type}
          onChange={(event) => setType(event.target.value)}
        >
          <Options options={LOGGED_TYPES} />
        </Select>
        <Button type="submit" disabled={!note.trim()} pending={Boolean(busy)}>
          Add
        </Button>
      </div>
    </form>
  );
}
