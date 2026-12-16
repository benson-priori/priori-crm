/**
 * Sales Desk API service.
 *
 * Backs the Sales Desk screens. Every function here is on the wire: it calls a
 * server route through `apiGet`/`apiPost`/`apiPatch` and is typed from the
 * generated contract. The fixtures the screens were built against are gone;
 * what remains of them is `salesDeskVocabulary.ts`, the display lists (stage
 * names, industries, closing reasons, currency symbols) transcribed from the
 * server's enums rather than invented here.
 *
 * The pipeline is `/deals`, companies are `/sales-desk/companies` (each may be
 * linked to a Business Central customer, whose billing profiles the company
 * drawer edits), the future pipeline is `/nurture`, and quotes are the quotes
 * module reached through `/deals/{id}/quotes`.
 *
 * Server ids are UUID strings, so every id in the view types below is a
 * `string`.
 *
 * Amounts are the server's, in the currency it priced them in. Nothing is
 * converted, discounted or totalled on this side: `money()` only parses the
 * decimal strings the API sends.
 *
 * The view types below are the screens' contract and stayed stable through the
 * migration, so wiring a function changed its body and not its callers.
 */

import { avatarColor } from "@/components/ui/avatar-utils";
import { apiDownload, apiGet, apiPatch, apiPost } from "@/lib/api";
import type { Schema } from "@/lib/apiTypes";
import type { PaginatedApiResponse } from "@/lib/types";
import {
    BILLING_CURRENCIES,
    CURRENCY_SYMBOLS,
    type BillingCurrency,
    type DealStage,
    type DealStageKey,
    type DealStatus,
    type QuoteCurrency,
    type QuoteStatus,
} from "./salesDeskVocabulary";

export {
    BILLING_CURRENCIES,
    QUOTE_CURRENCIES,
} from "./salesDeskVocabulary";
export type { QuoteCurrency, QuoteStatus } from "./salesDeskVocabulary";

export {
    DEAL_STAGES,
    INDUSTRIES,
    LOST_REASONS,
    PAYMENT_TERMS,
    TAX_TREATMENTS,
    taxTreatmentLabel,
} from "./salesDeskVocabulary";
export type { BillingCurrency, DealStage, DealStageKey, DealStatus } from "./salesDeskVocabulary";

export const DEFAULT_DESK_CURRENCY: BillingCurrency = "USD";

/**
 * Desk lists are working sets a rep scans in one go rather than pages through,
 * so they are read whole. 100 is the paginated endpoints' own per-page ceiling;
 * asking for more is a 422, not a bigger page.
 */
const LIST_PAGE_SIZE = 100;

/**
 * Read every page of a list endpoint.
 *
 * The desk shows whole lists, and the server caps a page at LIST_PAGE_SIZE, so
 * anything past the first page has to be followed rather than requested in one
 * go. Otherwise a book of more than a hundred deals would quietly show its
 * first hundred.
 */
async function apiGetAll<T>(
    path: string,
    params: Record<string, string | number | boolean | undefined | null> = {}
): Promise<T[]> {
    const rows: T[] = [];
    for (let page = 1; ; page++) {
        const response = await apiGet<PaginatedApiResponse<T>>(path, {
            ...params,
            page,
            per_page: LIST_PAGE_SIZE,
        });
        rows.push(...response.items);
        if (!response.metadata.has_next) return rows;
    }
}

// Response contracts. These mirror the shapes the future endpoints return.

/** KPI row: weighted forecast, unweighted pipeline, and closed-deal totals. */
export interface SalesDeskSummary {
    weighted_pipeline: number;
    total_pipeline: number;
    open_deal_count: number;
    won_amount: number;
    won_deal_count: number;
    lost_amount: number;
    lost_deal_count: number;
    currency: BillingCurrency;
}

/** One row of the "Active pipeline by stage" breakdown. */
export interface StagePipelineLine {
    stage: DealStage;
    amount: number;
    deal_count: number;
    /** Share of total open pipeline, 0 to 1, drives the bar width. */
    share: number;
}

/** One month of closed bookings. */
export interface BookingsPoint {
    month: string;
    won: number;
    lost: number;
}

/** One bar of the lost-deals-by-reason breakdown (#57). */
export interface CloseReasonSlice {
    /** The enumerated lost reason, spelled the way the server offers it. */
    reason: string;
    count: number;
    /** Share of all lost deals in scope, 0 to 1, drives the bar width. */
    share: number;
}

/** One rep's closed-won total measured against their quarter quota. */
export interface RepQuotaLine {
    id: string;
    name: string;
    initials: string;
    color: string;
    /** Closed-won in the period. Attainment is measured on won, not forecast. */
    won_value: number;
    quarter_target: number;
    /** Won as a share of quota, 0 to 1. May exceed 1 when a rep beats quota. */
    attainment: number;
}

/** A recently registered company, newest first. */
export interface RecentCompany {
    id: string;
    name: string;
    industry: string;
    contact: string;
    billing_currency: BillingCurrency;
    /** ISO date (yyyy-mm-dd). */
    registered_on: string;
}

/** A line in a deal's history. */
export interface DealRecord {
    id: string;
    stage: string;
    note: string;
    /** ISO date (yyyy-mm-dd). */
    logged_on: string;
    author: string | null;
}

/** A pipeline row. Amounts are in the deal's own currency. */
export interface PipelineDeal {
    id: string;
    deal_number: string;
    company_id: string;
    company_name: string;
    /** What is being sold. */
    name: string;
    /** Annual contract value. */
    value: number;
    /** Value times the chance of winning. */
    weighted_value: number;
    billing_currency: BillingCurrency;
    stage: DealStageKey;
    /** Stage label, or "Won" / "Lost" once closed. */
    stage_label: string;
    status: DealStatus | "parked";
    close_reason: string | null;
    expected_close: string | null;
    owner_id: string;
    owner_name: string;
    owner_initials: string;
    owner_color: string;
    /** Days since the last logged record. */
    idle_days: number;
    follow_up: { date: string; type: string; note: string | null; overdue: boolean } | null;
}

/** Someone a deal, prospect or company can be assigned to. */
export interface SalesRep {
    id: string;
    name: string;
    initials: string;
    color: string;
}

/** The pipeline header: open deals by stage in one currency, never converted. */
export interface PipelineSummary {
    currency: BillingCurrency;
    open_count: number;
    won_count: number;
    lost_count: number;
    open_value: number;
    weighted_value: number;
    stages: Array<{ key: DealStageKey; label: string; deal_count: number; value: number }>;
    /** Currencies open deals are in, so one left out of the totals is named. */
    currencies: string[];
}

/** A company's posting profile, as shown on the deal drawer. */
export interface BillingProfile {
    code: string;
    terms: string;
    tax: string;
    synced: boolean;
}

function toDealRecord(record: Schema<"DealActivityResponse">): DealRecord {
    return {
        id: record.id,
        stage: record.stage_label,
        note: record.note,
        logged_on: record.activity_date,
        author: record.author?.name ?? null,
    };
}

/** Server deal to pipeline row. Every derived figure is server-computed. */
function toPipelineDeal(record: Schema<"DealSummaryRow">): PipelineDeal {
    const closed = { won: "Won", lost: "Lost" } as Record<string, string>;
    return {
        id: record.id,
        deal_number: record.deal_number,
        company_id: record.company.id,
        company_name: record.company.name,
        name: record.name,
        value: money(record.value),
        weighted_value: money(record.weighted_value),
        billing_currency: record.currency as BillingCurrency,
        stage: record.stage,
        stage_label: closed[record.status] ?? record.stage_label,
        status: record.status,
        close_reason: record.close_reason,
        expected_close: record.expected_close,
        owner_id: record.owner.id,
        owner_name: record.owner.name,
        owner_initials: record.owner.initials,
        owner_color: avatarColor(record.owner.id),
        idle_days: record.idle_days,
        follow_up: record.follow_up,
    };
}



/**
 * Everything the dashboard renders, in one payload.
 *
 * The server computes these together under a repeatable-read snapshot, so the
 * KPI row, the stage split and the bookings trend are guaranteed to agree with
 * one another. Splitting them across requests would reintroduce the tearing
 * that snapshot exists to prevent.
 */
export interface SalesDeskDashboard {
    summary: SalesDeskSummary;
    by_stage: StagePipelineLine[];
    bookings: BookingsPoint[];
    close_reasons: CloseReasonSlice[];
    rep_quota: RepQuotaLine[];
    recent_companies: RecentCompany[];
}

/** Money crosses the wire as a decimal string; the views want numbers. */
const money = (value: string | number | null | undefined): number => Number(value ?? 0);

/**
 * The Sales Desk dashboard, optionally scoped to one owner and expressed in
 * one reporting currency.
 *
 * Amounts arrive already converted server-side into the requested currency
 * (USD when omitted), which the payload names. There is no client-side FX
 * conversion here.
 */
export async function getSalesDeskDashboard(
    ownerId?: string,
    currency?: BillingCurrency
): Promise<SalesDeskDashboard> {
    const data = await apiGet<Schema<"SalesDeskDashboardResponse">>(
        "/sales-desk/dashboard",
        { owner: ownerId, currency }
    );
    const kpis = data.kpis;

    return {
        summary: {
            weighted_pipeline: money(kpis.pipeline_weighted.value),
            total_pipeline: money(kpis.total_arr_pipeline.value),
            open_deal_count: kpis.pipeline_weighted.open_deal_count,
            won_amount: money(kpis.won_this_period.value),
            won_deal_count: kpis.won_this_period.deal_count,
            lost_amount: money(kpis.lost_this_period.value),
            lost_deal_count: kpis.lost_this_period.deal_count,
            currency: data.currency as BillingCurrency,
        },
        by_stage: data.pipeline_by_stage.map((line) => ({
            // `stage` is the wire enum ("proposal_quote"); the desk labels
            // stages the way the server spells them for display.
            stage: line.stage_label as DealStage,
            amount: money(line.value),
            deal_count: line.deal_count,
            share: line.share,
        })),
        bookings: data.bookings_12_months.map((point) => ({
            month: point.label,
            won: money(point.won_value),
            lost: money(point.lost_value),
        })),
        close_reasons: data.close_reasons.map((line) => ({
            reason: line.reason,
            count: line.count,
            share: line.share,
        })),
        rep_quota: data.rep_quota.map((line) => ({
            id: line.user.id,
            name: line.user.name,
            initials: line.user.initials,
            color: avatarColor(line.user.id),
            won_value: money(line.won_value),
            quarter_target: money(line.quota),
            attainment: line.percent,
        })),
        recent_companies: data.recent_companies.map((company) => ({
            id: String(company.id),
            name: company.name,
            industry: company.industry ?? "",
            contact: company.contact,
            billing_currency: company.currency as BillingCurrency,
            registered_on: company.created_date,
        })),
    };
}

// Pipeline endpoints

export interface PipelineQuery {
    /** Restrict to one rep's book. Omit for the whole team. */
    ownerId?: string;
    companyId?: string;
    status?: DealStatus;
}

/** Pipeline rows, in the order the server lists them. */
export async function getPipelineDeals(query: PipelineQuery = {}): Promise<PipelineDeal[]> {
    const rows = await apiGetAll<Schema<"DealSummaryRow">>("/deals", {
        ownerId: query.ownerId,
        companyId: query.companyId,
        tab: query.status ?? "all",
    });
    return rows.map(toPipelineDeal);
}

/** The whole pipeline as a CSV file, which the server builds. */
export async function exportPipelineCsv(query: PipelineQuery = {}): Promise<Blob> {
    return apiDownload("/sales-desk/exports/pipeline", {
        ownerId: query.ownerId,
        tab: query.status ?? "all",
    });
}

export async function getPipelineSummary(
    currency: BillingCurrency,
    ownerId?: string
): Promise<PipelineSummary> {
    const data = await apiGet<Schema<"DealPipelineSummary">>("/deals/summary", {
        currency,
        ownerId,
    });
    return {
        currency: data.currency as BillingCurrency,
        open_count: data.open,
        won_count: data.won,
        lost_count: data.lost,
        open_value: money(data.open_value),
        weighted_value: money(data.weighted_value),
        stages: data.stages.map((line) => ({
            key: line.stage,
            label: line.stage_label,
            deal_count: line.deal_count,
            value: money(line.value),
        })),
        currencies: Object.keys(data.open_by_currency),
    };
}

/** Everyone a deal or company can be assigned to. */
export async function getSalesReps(): Promise<SalesRep[]> {
    const people = await apiGet<Schema<"PersonResponse">[]>("/sales-desk/reps");
    return people.map((person) => ({ ...person, color: avatarColor(person.id) }));
}

/** One deal plus its history and the billing profile it will invoice against. */
export interface DealDetail {
    deal: PipelineDeal;
    history: DealRecord[];
    /** Null until the company is a customer billed in the deal's currency. */
    billing_profile: BillingProfile | null;
}

export async function getDealDetail(dealId: string): Promise<DealDetail> {
    const record = await apiGet<Schema<"DealResponse">>(`/deals/${dealId}`);
    const profile = record.billing_profile;
    return {
        deal: toPipelineDeal(record),
        history: record.activities.map(toDealRecord),
        billing_profile: profile && {
            code: profile.code,
            terms: profile.payment_terms,
            tax: profile.tax_treatment,
            synced: profile.synced,
        },
    };
}

// Pipeline writes
//
// Each resolves with the server's updated deal, so callers refresh from the
// returned value rather than refetching the list.

export interface NewDealInput {
    companyId: string;
    ownerId: string;
    /** What is being sold. */
    name: string;
    /** Annual value (ARR) in `currency`, not converted. */
    value: number;
    currency: BillingCurrency;
    /** ISO date (yyyy-mm-dd). */
    expectedClose: string;
}

/** Open a deal at Activation. */
export async function createDeal(input: NewDealInput): Promise<PipelineDeal> {
    const deal = await apiPost<Schema<"DealResponse">>("/deals", input);
    // A new open deal changes the desk's scoreboards, which subscribed views
    // read off this signal.
    announceDeskChange();
    return toPipelineDeal(deal);
}

/** Record what happened without moving the deal. */
export async function logDealActivity(dealId: string, note: string): Promise<void> {
    await apiPost<Schema<"DealResponse">>(`/deals/${dealId}/activities`, { note });
}

/** Move an open deal to another stage. */
export async function moveDeal(dealId: string, stage: DealStageKey): Promise<void> {
    await apiPost<Schema<"DealResponse">>(`/deals/${dealId}/stage`, { stage });
}

/** Close the deal as won or lost. Only a lost deal has a reason. */
export async function closeDeal(
    dealId: string,
    outcome: Extract<DealStatus, "won" | "lost">,
    reason: string | null,
    note: string
): Promise<void> {
    await apiPost<Schema<"DealResponse">>(`/deals/${dealId}/close`, {
        result: outcome,
        ...(outcome === "lost" ? { reason } : {}),
        note: note.trim() || null,
    });
}

/** Put a closed deal back in the pipeline. */
export async function reopenDeal(dealId: string): Promise<void> {
    await apiPost<Schema<"DealResponse">>(`/deals/${dealId}/reopen`, {});
}

/**
 * Park the deal out of the active pipeline until a date, so it resurfaces in
 * the future pipeline when due.
 */
export async function moveDealToFuturePipeline(
    dealId: string,
    note: string,
    engageInDays = 90
): Promise<void> {
    const until = new Date();
    until.setDate(until.getDate() + engageInDays);
    await apiPost<Schema<"DealResponse">>(`/deals/${dealId}/park`, {
        note,
        parkedUntil: until.toISOString().slice(0, 10),
    });
    // The deal reappears as a prospect, which the future-pipeline badge counts.
    announceDeskChange();
}

// Parked deals — the future pipeline's other half (nurture prospects being
// the first). A parked deal keeps its recorded stage as resume_stage and
// waits for its re-engage date, when the future-pipeline badge counts it due.

/** A parked deal, shaped for the future-pipeline page's cards. */
export interface ParkedDealRow {
    id: string;
    company: string;
    name: string;
    /** Annual contract value in the deal's own billing currency. */
    value: number;
    billing_currency: BillingCurrency;
    /** The stage the deal was parked at, where resuming returns it. */
    resume_stage_label: string;
    /** ISO date (yyyy-mm-dd) the parking ends. */
    parked_until: string;
    /** Days until that date. Negative once it has passed. */
    days_until: number;
    urgency: ProspectUrgency;
    owner_id: string;
    owner_name: string;
    owner_initials: string;
    owner_color: string;
}

/**
 * Due state for a parked deal's re-engage date. Nurture rows get this from
 * the server; a deal only carries the date, so it is a date-only subtraction
 * in the browser's timezone, which can disagree with the server's org-local
 * boundary right around midnight — the badge stays a reading, the resume
 * endpoint stays the authority.
 */
function parkedDueState(parkedUntil: string): {
    days_until: number;
    urgency: ProspectUrgency;
} {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const due = new Date(`${parkedUntil}T00:00:00`);
    const days = Math.round((due.getTime() - today.getTime()) / 86_400_000);
    return {
        days_until: days,
        urgency: days < 0 ? "overdue" : days === 0 ? "today" : "scheduled",
    };
}

function toParkedDealRow(record: Schema<"DealSummaryRow">): ParkedDealRow {
    const { days_until, urgency } = parkedDueState(record.parked_until ?? "");
    return {
        id: record.id,
        company: record.company.name,
        name: record.name,
        value: money(record.value),
        billing_currency: record.currency as BillingCurrency,
        resume_stage_label: record.stage_label,
        parked_until: record.parked_until ?? "",
        days_until,
        urgency,
        owner_id: record.owner.id,
        owner_name: record.owner.name,
        owner_initials: record.owner.initials,
        owner_color: avatarColor(record.owner.id),
    };
}

/**
 * Parked deals, soonest re-engage date first.
 *
 * The deals list has no parked-only tab (its tabs are all/open/won/lost), so
 * this reads the full list and keeps the parked rows — the same set "All
 * deals" carries and "Open" excludes on the pipeline.
 */
export async function getParkedDeals(ownerId?: string): Promise<ParkedDealRow[]> {
    const rows = await apiGetAll<Schema<"DealSummaryRow">>("/deals", {
        tab: "all",
        ownerId,
    });
    return rows
        .filter((record) => record.status === "parked")
        .map(toParkedDealRow)
        .sort((a, b) => a.parked_until.localeCompare(b.parked_until));
}

/**
 * Return a parked deal to the stage it was parked at (its resume_stage).
 * The server refuses non-parked deals with a 400.
 */
export async function resumeDeal(dealId: string): Promise<PipelineDeal> {
    const deal = await apiPost<Schema<"DealResponse">>(`/deals/${dealId}/resume`, {});
    // The deal leaves the future pipeline's due queue and rejoins the open book.
    announceDeskChange();
    return toPipelineDeal(deal);
}

// Company endpoints

/** A company's posting profile in one currency, as the UI consumes it. */
export interface CompanyBillingProfile {
    currency: BillingCurrency;
    code: string;
    terms: string;
    tax: string;
    /** Credit ceiling expressed in this profile's own currency. */
    credit_limit: number;
    synced: boolean;
    /** True when this is the company's default transacting currency. */
    is_default: boolean;
    /** Optimistic-locking version, echoed back as `expectedVersion` on edits. */
    version: number;
}

/** A row in the companies directory. */
export interface CompanyRow {
    id: string;
    name: string;
    industry: string;
    contact: string;
    email: string;
    phone: string;
    tenant: string | null;
    currency: BillingCurrency;
    status: "prospect" | "onboarding" | "customer";
    registered_on: string;
    owner_id: string;
    owner_name: string;
    owner_initials: string;
    owner_color: string;
    /** The Business Central customer it is linked to, if it is one yet. */
    customer_id: string | null;
    /** Open deals, one total per currency. */
    open_pipeline: Array<{ currency: string; value: number; deal_count: number }>;
}

export interface CompanyDetail {
    company: CompanyRow;
    /** The linked customer's billing profiles; empty for a prospect. */
    profiles: CompanyBillingProfile[];
    deals: PipelineDeal[];
}

function toCompanyRow(record: Schema<"CompanyResponse">): CompanyRow {
    return {
        id: record.id,
        name: record.name,
        industry: record.industry ?? "",
        contact: record.contact ?? "",
        email: record.email ?? "",
        phone: record.phone ?? "",
        tenant: record.tenant_domain,
        currency: record.currency as BillingCurrency,
        status: record.status,
        registered_on: record.created_at,
        owner_id: record.owner?.id ?? "",
        owner_name: record.owner?.name ?? "—",
        owner_initials: record.owner?.initials ?? "—",
        owner_color: avatarColor(record.owner?.id ?? ""),
        customer_id: record.customer?.id ?? null,
        open_pipeline: record.open_pipeline.map((total) => ({
            ...total,
            value: money(total.value),
        })),
    };
}

/** The companies directory, by name. */
export async function getCompanyList(search?: string): Promise<CompanyRow[]> {
    const rows = await apiGetAll<Schema<"CompanyResponse">>("/sales-desk/companies", {
        search: search?.trim() || undefined,
    });
    return rows.map(toCompanyRow);
}

/** One company with its deals and billing profiles, for the drawer. */
export async function getCompanyDetail(companyId: string): Promise<CompanyDetail> {
    const [record, deals] = await Promise.all([
        apiGet<Schema<"CompanyDetailResponse">>(`/sales-desk/companies/${companyId}`),
        getPipelineDeals({ companyId }),
    ]);
    const company = toCompanyRow(record);
    return {
        company,
        deals,
        profiles: company.customer_id ? await getBillingProfiles(company.customer_id) : [],
    };
}

async function getBillingProfiles(customerId: string): Promise<CompanyBillingProfile[]> {
    const customer = await apiGet<Schema<"CustomerResponse">>(`/customers/${customerId}`);
    return (customer.billing_profiles ?? []).map((profile) => ({
        currency: profile.currency as BillingCurrency,
        code: profile.code,
        terms: profile.payment_terms,
        tax: profile.tax_treatment,
        credit_limit: money(profile.credit_limit),
        synced: profile.synced,
        is_default: profile.currency === customer.primary_currency,
        version: profile.version,
    }));
}

/** Commercial terms a user may change on a billing profile. */
export interface BillingProfilePatch {
    terms?: string;
    tax?: string;
    /** In the profile's own currency, which is how it is stored. */
    credit_limit?: number;
}

/**
 * Edit a profile's terms. Any change clears the sync flag: accounting is
 * holding the previous terms until the profile is pushed again.
 *
 * The endpoint uses optimistic locking: `expectedVersion` must be the
 * profile's `version` from the last read, and a stale value returns 409.
 */
export async function updateBillingProfile(
    customerId: string,
    currency: BillingCurrency,
    patch: BillingProfilePatch,
    expectedVersion: number
): Promise<void> {
    if (patch.credit_limit !== undefined) {
        if (!Number.isFinite(patch.credit_limit) || patch.credit_limit < 0) {
            throw new Error("Credit limit must be a positive number.");
        }
    }

    await apiPatch<Schema<"BillingProfileResponse">>(
        `/customers/${customerId}/profiles/${currency}?expectedVersion=${expectedVersion}`,
        {
            ...(patch.terms !== undefined ? { paymentTerms: patch.terms } : {}),
            ...(patch.tax !== undefined ? { taxTreatment: patch.tax } : {}),
            ...(patch.credit_limit !== undefined
                ? { creditLimit: String(patch.credit_limit) }
                : {}),
        }
    );
    announceDeskChange();
}

/** Push one currency profile to accounting. */
export async function syncBillingProfile(
    customerId: string,
    currency: BillingCurrency
): Promise<void> {
    await apiPost<Schema<"BillingProfileResponse">>(
        `/customers/${customerId}/profiles/${currency}/sync`,
        {}
    );
    announceDeskChange();
}

/** Fields collected when adding a company. Only the name is required. */
export interface NewCompanyInput {
    name: string;
    industry: string;
    contact: string;
    email: string;
    phone: string;
    tenant: string;
    currency: BillingCurrency;
    ownerId: string;
}

/** Add a company. It is a prospect until it is linked to a customer. */
export async function createCompany(input: NewCompanyInput): Promise<CompanyRow> {
    if (!input.name.trim()) throw new Error("Company name is required.");
    const created = await apiPost<Schema<"CompanyDetailResponse">>("/sales-desk/companies", {
        name: input.name.trim(),
        industry: input.industry.trim() || null,
        contact: input.contact.trim() || null,
        email: input.email.trim() || null,
        phone: input.phone.trim() || null,
        tenantDomain: input.tenant.trim() || null,
        currency: input.currency,
        ownerId: input.ownerId || null,
    });
    announceDeskChange();
    return toCompanyRow(created);
}

// Future pipeline endpoints

/** How urgent a prospect's engage-by date is. */
export type ProspectUrgency = "overdue" | "today" | "scheduled";

export interface ProspectRow {
    id: string;
    company: string;
    contact: string;
    note: string;
    /** ISO date (yyyy-mm-dd) the prospect should be picked up. */
    engage_on: string;
    /** Days until that date. Negative once it has passed. */
    days_until: number;
    urgency: ProspectUrgency;
    /** Chip text exactly as the server computed it: "Overdue", "Today", "45d". */
    due_label: string;
    estimated_arr: number;
    owner_id: string;
    owner_name: string;
    owner_initials: string;
    owner_color: string;
}

export interface FuturePipelineSummary {
    prospect_count: number;
    /** Prospects whose engage-by date has arrived or passed. */
    due_count: number;
    total_estimated_arr: number;
    currency: BillingCurrency;
}

/** Server due-state to the urgency the chips and dots key on. */
const urgencyOf = (state: string): ProspectUrgency =>
    state === "overdue" ? "overdue" : state === "today" ? "today" : "scheduled";

function toProspectRow(record: Schema<"NurtureProspectResponse">): ProspectRow {
    const owner = record.owner;
    return {
        id: record.id,
        company: record.company,
        contact: record.contact ?? "",
        note: record.note ?? "",
        engage_on: record.engage_on,
        // The server counts against the org-local accounting boundary; a
        // client-side date subtraction would disagree either side of midnight.
        days_until: record.due_state.in_days ?? 0,
        urgency: urgencyOf(record.due_state.state),
        due_label: record.due_state.label,
        estimated_arr: money(record.est_arr),
        owner_id: owner?.id ?? "",
        owner_name: owner?.name ?? "—",
        owner_initials: owner?.initials ?? "—",
        owner_color: avatarColor(owner?.id ?? ""),
    };
}

/** Nurtured prospects, soonest engage-by date first. */
export async function getProspects(
    search?: string,
    ownerId?: string
): Promise<ProspectRow[]> {
    const rows = await apiGetAll<Schema<"NurtureProspectResponse">>("/nurture", {
        search: search?.trim() || undefined,
        ownerId,
    });
    return rows.map(toProspectRow);
}

/** Headline counts for the future pipeline. */
export async function getFuturePipelineSummary(
    ownerId?: string,
    search?: string
): Promise<FuturePipelineSummary> {
    const summary = await apiGet<Schema<"NurtureSummary">>("/nurture/summary", {
        ownerId,
        search: search?.trim() || undefined,
    });
    return {
        prospect_count: summary.count,
        due_count: summary.due_now,
        total_estimated_arr: money(summary.total_est_arr),
        currency: DEFAULT_DESK_CURRENCY,
    };
}

/**
 * The notification bell total plus the grouped counts feeding the sidebar
 * badges. One server payload backs both, so the bell can never disagree with
 * the badges it summarises (#45: total is ALWAYS the sum of the groups).
 */
export interface SalesDeskNotifications {
    total: number;
    companies_unsynced: number;
    future_pipeline_due: number;
    upcoming: number;
    stale_deals: number;
}

/** Bell + sidebar badge counts, optionally scoped to one owner. */
export async function getSalesDeskNotifications(
    ownerId?: string
): Promise<SalesDeskNotifications> {
    return apiGet<Schema<"SalesDeskNotificationsResponse">>("/sales-desk/notifications", {
        owner: ownerId,
    });
}

/** Fields collected when planning a prospect. */
export interface NewProspectInput {
    company: string;
    contact: string;
    note: string;
    /** ISO date (yyyy-mm-dd). Omitted lets the server default to +90 days. */
    engageOn: string;
    estimatedArr: number;
    ownerId: string;
}

export async function addProspect(input: NewProspectInput): Promise<ProspectRow> {
    const created = await apiPost<Schema<"NurtureProspectResponse">>("/nurture", {
        company: input.company.trim(),
        contact: input.contact.trim() || null,
        note: input.note.trim() || null,
        engageOn: input.engageOn || null,
        estArr: input.estimatedArr,
        ownerId: input.ownerId || null,
    });
    // A prospect planned for today lands straight in the due queue.
    announceDeskChange();
    return toProspectRow(created);
}

/**
 * Open a deal with a prospect's company and drop the prospect.
 *
 * The server finds the company by name, or adds it. The estimate carries over
 * as the deal's value only in US dollars, which is what it was made in.
 */
export async function engageProspect(prospectId: string): Promise<{ dealId: string }> {
    const deal = await apiPost<Schema<"DealResponse">>(`/nurture/${prospectId}/engage`, {
        currency: DEFAULT_DESK_CURRENCY,
    });
    // The prospect leaves the due queue behind the nav badge.
    announceDeskChange();
    return { dealId: deal.id };
}

// Onboarding endpoints

export interface OnboardingTask {
    /**
     * The server's 1-based step number, which is both what the card counts off
     * and the path segment the toggle endpoint takes. Named for what it is so
     * neither use has to guess at the base.
     */
    position: number;
    label: string;
    completed: boolean;
}

export interface OnboardingRow {
    id: string;
    company_id: string;
    company_name: string;
    plan: string;
    tasks: OnboardingTask[];
    completed_count: number;
    total_count: number;
    /** Completed share, 0 to 1. */
    progress: number;
}

/**
 * Server checklist to view row.
 *
 * Steps carry their own `position`, which is what the toggle endpoint keys on,
 * so it is preserved rather than re-derived from array order.
 */
function toOnboardingRow(record: Schema<"OnboardingResponse">): OnboardingRow {
    const tasks: OnboardingTask[] = record.steps.map((step) => ({
        position: step.position,
        label: step.label,
        completed: step.done,
    }));

    return {
        id: record.id,
        company_id: record.company_id,
        company_name: record.company_name,
        plan: record.plan_label,
        tasks,
        completed_count: record.tasks_completed,
        total_count: record.tasks_total,
        progress: record.tasks_total ? record.tasks_completed / record.tasks_total : 0,
    };
}

/** Delivery checklists, least complete first, the ones needing work lead. */
export async function getOnboardingList(search?: string): Promise<OnboardingRow[]> {
    const rows = await apiGetAll<Schema<"OnboardingResponse">>("/onboardings", {
        search: search?.trim() || undefined,
    });
    return rows
        .map(toOnboardingRow)
        .sort((first, second) => first.progress - second.progress);
}

/** Tick or untick one delivery step. */
export async function setOnboardingTask(
    onboardingId: string,
    taskPosition: number
): Promise<OnboardingRow> {
    return toOnboardingRow(
        await apiPost<Schema<"OnboardingResponse">>(
            `/onboardings/${onboardingId}/tasks/${taskPosition}/toggle`,
            {}
        )
    );
}

/**
 * Called whenever a desk write lands, so views that outlive the screen doing
 * the writing (the sidebar's queue counts) can re-read. Returns an
 * unsubscribe.
 *
 * Deliberately a bare notification rather than a cache: the desk has no client
 * store to invalidate, and each listener re-reads exactly what it needs.
 */
export function subscribeToDeskChanges(listener: () => void): () => void {
    deskListeners.add(listener);
    return () => {
        deskListeners.delete(listener);
    };
}

const deskListeners = new Set<() => void>();

/** Announce a write. Listener failures must not break the write that caused them. */
function announceDeskChange(): void {
    deskListeners.forEach((listener) => {
        try {
            listener();
        } catch {
            // A stale subscriber is not the writer's problem.
        }
    });
}

// Quotes & pricing endpoints

/** A row on the partner price list. All amounts in USD. */
export interface PriceListRow {
    name: string;
    monthly_per_seat: number;
    annual_per_seat: number;
    /** Annual contract value for ten seats, the usual sanity-check column. */
    ten_seat_arr: number;
}

/** The org's sales pricing: what it sells, and on what annual terms. */
export interface SalesPricing {
    catalog: PriceListRow[];
    /**
     * Percentage points off the per-seat monthly price for annual billing.
     * The builder names it on its billing control and the server applies it,
     * so reading it here keeps the label honest if an org changes it.
     */
    annual_discount_percent: number;
    /** When the organisation last checked its exchange rates (ISO date), if it said. */
    rates_as_of: string | null;
}

/**
 * The org's price list and annual terms.
 *
 * The annual and ten-seat figures are computed server-side so the table and
 * the quote builder can never disagree about what list price means.
 */
export async function getSalesPricing(): Promise<SalesPricing> {
    const settings = await apiGet<Schema<"SalesPricingSettings">>(
        "/owner/settings/sales-pricing"
    );
    return {
        annual_discount_percent: money(settings.annual_billing_discount_pct),
        rates_as_of: settings.rates_as_of ?? null,
        catalog: settings.catalog.map((entry) => ({
            name: entry.name,
            monthly_per_seat: money(entry.usd_price),
            annual_per_seat: money(entry.usd_per_seat_year),
            ten_seat_arr: money(entry.usd_ten_seat_arr),
        })),
    };
}

/** Just the price table, for the screen that only renders it. */
export async function getPriceList(): Promise<PriceListRow[]> {
    return (await getSalesPricing()).catalog;
}

export interface QuoteRow {
    id: string;
    /** User-facing reference ("Q-2031"), which is what every screen labels. */
    quote_number: string;
    company_id: string;
    company_name: string;
    profile_code: string;
    currency: BillingCurrency;
    /** Gross total converted to USD, which is how the list compares quotes. */
    total_usd: number;
    status: QuoteStatus;
    /** ISO date (yyyy-mm-dd). */
    issued_on: string;
    /** Deal the quote was raised from (deal drawer, #47), or null. */
    deal_id: string | null;
}

function toQuoteRow(quote: Schema<"QuoteSummary">): QuoteRow {
    return {
        id: quote.id,
        quote_number: quote.quote_number,
        company_id: quote.customer_id,
        company_name: quote.customer_name,
        profile_code: quote.billing_profile_code ?? "",
        currency: quote.currency as BillingCurrency,
        total_usd: money(quote.total_usd_equivalent ?? quote.total_due),
        status: quote.display_status as QuoteStatus,
        issued_on: quote.transaction_date,
        deal_id: quote.deal_id ?? null,
    };
}

/** Saved quotes, newest first. */
export async function getQuoteList(): Promise<QuoteRow[]> {
    const rows = await apiGetAll<Schema<"QuoteSummary">>("/quotes");
    return rows.map(toQuoteRow);
}

/** How a quote line is billed. Annual trades a 15% discount for a year's commitment. */
export type BillingPeriod = "monthly" | "annual";

/** One line as the builder holds it, before pricing. */
export interface QuoteLineInput {
    product: string;
    seats: number;
    billing: BillingPeriod;
    /** Extra partner discount, 0 to 100. */
    discountPercent: number;
}

/** One priced line, in the currency the quote is written in. */
export interface PricedQuoteLine {
    /** Undiscounted list price per seat per month. */
    list_per_seat_month: number;
    /** What the customer actually pays per seat per month. */
    per_seat_month: number;
    /** True when any discount applies, so the UI can strike the list price. */
    is_discounted: boolean;
    /** Per month for monthly lines, per year for annual ones. */
    line_total: number;
    /** "per month" or "per year", as the server labels the period. */
    period_label: string;
}

export interface PricedQuote {
    lines: PricedQuoteLine[];
    subtotal: number;
    /** The profile's tax treatment, e.g. "VAT 16%" or "Zero-rated (export)". */
    tax_label: string;
    tax_amount: number;
    total: number;
    /** The billing currency the server actually priced in. */
    currency: BillingCurrency;
    /** The profile the quote posts against. Always present when priced. */
    profile: BillingProfile;
    /**
     * The total in supported quote currencies (USD and KES). Drives the "≈" line.
     */
    conversions: Partial<Record<QuoteCurrency, number>>;
}

/** A quote-builder line as the server's prefill contract expects it. */
const toLineInput = (line: QuoteLineInput) => ({
    product: line.product,
    seats: Math.max(0, Math.trunc(line.seats)),
    billingPeriod: line.billing,
    extraDiscountPct: String(clampPercent(line.discountPercent)),
});

/**
 * Price a set of lines against a deal.
 *
 * Every figure here is the server's: catalogue list price, the annual
 * billing discount, the extra discount, the VAT line and the currency
 * conversions all come back from `/deals/{id}/quotes/preview`, which shares
 * `calculate_totals` with the create path, so a preview can never disagree
 * with what saving would persist.
 *
 * Tax follows the *profile*, not the currency: a KES profile carries VAT at
 * 16%, a USD profile is a zero-rated export. `currency` may be left null to
 * take the deal's own billing currency.
 */
export async function priceQuote(
    dealId: string,
    lines: QuoteLineInput[],
    currency: BillingCurrency | null
): Promise<PricedQuote> {
    const preview = await apiPost<Schema<"DealQuotePreviewResponse">>(
        `/deals/${dealId}/quotes/preview`,
        {
            lines: lines.map(toLineInput),
            ...(currency === null ? {} : { currency }),
        }
    );

    const total = money(preview.total_due);
    return {
        lines: preview.lines.map((line) => {
            const list = money(line.list_price_per_user_month);
            const discounted = money(line.discounted_price_per_user_month);
            return {
                list_per_seat_month: list,
                per_seat_month: discounted,
                is_discounted: discounted < list,
                line_total: money(line.line_total),
                period_label: line.period_label,
            };
        }),
        subtotal: money(preview.subtotal),
        tax_label: preview.tax_label,
        tax_amount: money(preview.tax_total),
        total,
        currency: preview.currency as BillingCurrency,
        profile: {
            code: preview.billing_profile.code,
            terms: preview.billing_profile.payment_terms,
            tax: preview.billing_profile.tax_treatment,
            synced: preview.billing_profile.synced,
        },
        conversions: {
            USD: money(preview.conversions.usd),
            [preview.currency as BillingCurrency]: total,
        },
    };
}

/**
 * A line with no seats contributes nothing, so a quote made only of such
 * lines totals zero. Saving that produces a document nobody can act on.
 */
export const MIN_SEATS = 1;

const clampPercent = (value: number) =>
    Number.isFinite(value) ? Math.min(Math.max(value, 0), 99) : 0;

export const isBillingCurrency = (currency: QuoteCurrency): currency is BillingCurrency =>
    BILLING_CURRENCIES.includes(currency as BillingCurrency);

export interface SaveQuoteInput {
    /**
     * The deal the quote is raised from. Quotes belong to deals server-side:
     * the customer, the reference sequence and the billing profile are all
     * derived from it, so there is no company-only save.
     */
    dealId: string;
    /** Null takes the deal's own billing currency. */
    currency: BillingCurrency | null;
    lines: QuoteLineInput[];
}

/**
 * A newly created quote, as much of it as the create response carries.
 *
 * Narrower than `QuoteRow` on purpose: the quotes module's create response
 * has no company name, profile code or USD equivalent on it, and inventing
 * them client-side is exactly the drift the preview/create split avoids. The
 * builder already holds the profile from its preview, and the list refreshes
 * from `getQuoteList` straight after.
 */
export interface SavedQuote {
    id: string;
    quote_number: string;
    currency: BillingCurrency;
    /** In the quote's own currency. */
    total_due: number;
    status: QuoteStatus;
}

/**
 * Save a quote against the deal's profile for the chosen currency.
 *
 * Saves as Draft; pushing it through to accounting is a separate step, which
 * is what the Synced status on the list records.
 */
export async function saveQuote(input: SaveQuoteInput): Promise<SavedQuote> {
    if (input.lines.length === 0) throw new Error("Add at least one line.");
    if (input.lines.some((line) => !(line.seats >= MIN_SEATS))) {
        throw new Error(`Every line needs at least ${MIN_SEATS} seat.`);
    }

    const quote = await apiPost<Schema<"QuoteResponse">>(
        `/deals/${input.dealId}/quotes`,
        {
            lines: input.lines.map(toLineInput),
            ...(input.currency === null ? {} : { currency: input.currency }),
        }
    );

    return {
        id: quote.id,
        quote_number: quote.quote_number,
        currency: quote.currency as BillingCurrency,
        total_due: money(quote.total_due),
        status: quote.display_status as QuoteStatus,
    };
}

/** Push a saved quote to the quotations module. */
export async function syncQuote(quoteId: string): Promise<void> {
    // "Posts to {profile}" on the desk is the quotes module's conversion to an
    // invoice: QuoteDisplayStatus maps Synced <- invoiced, i.e. pushed through
    // to accounting. There is no separate sync route, and adding one would
    // give the same state two owners.
    await apiPost<Schema<"QuoteConvertToInvoiceResponse">>(
        `/quotes/${quoteId}/convert-to-invoice`,
        {}
    );
}

/**
 * Thrown when a quote cannot be issued because the billing profile it posts
 * against has never been pushed to accounting. Carries the company id so the
 * UI can deep-link straight into the company drawer's sync flow (#46).
 *
 * The guard is raised on the desk rather than by the quotes module: the
 * module's mark-sent transition only cares about the quote's own status, and
 * the sync state lives on the customer's billing profile, which the desk
 * already has from the companies list.
 */
export class UnsyncedProfileError extends Error {
    readonly companyId: string;
    readonly profileCode: string;

    constructor(companyId: string, profileCode: string) {
        super(
            `Profile ${profileCode} has not been synced to accounting yet. ` +
            "Push the profile first, then issue the quote."
        );
        this.name = "UnsyncedProfileError";
        this.companyId = companyId;
        this.profileCode = profileCode;
    }
}

/**
 * Issue a Draft quote. The mark-sent transition is what moves a quote from
 * Draft to Pending on the desk.
 */
export async function pushQuoteToAccounting(quoteId: string): Promise<SavedQuote> {
    const sent = await apiPost<Schema<"QuoteResponse">>(`/quotes/${quoteId}/mark-sent`, {});
    return {
        id: sent.id,
        quote_number: sent.quote_number,
        currency: sent.currency as BillingCurrency,
        total_due: money(sent.total_due),
        status: sent.display_status as QuoteStatus,
    };
}

// Formatting

/** An organisation may use currencies this screen has no symbol for. */
const symbolOf = (currency: string) =>
    (CURRENCY_SYMBOLS as Record<string, string>)[currency] ?? `${currency} `;

/**
 * Format a desk amount the way the design does: currency symbol, thousands
 * separators, no minor units. Deal values are whole-currency annual contract
 * sums, so cents would be noise.
 */
export function formatDeskMoney(
    amount: number,
    currency: QuoteCurrency = DEFAULT_DESK_CURRENCY
): string {
    return `${symbolOf(currency)}${Math.round(amount).toLocaleString("en-US")}`;
}

/**
 * Money to the minor unit, for quotes.
 *
 * Deal values are whole-currency annual sums where cents are noise, but a
 * quote is a priced offer: per-seat rates and VAT both land on fractions,
 * and a rounded line would not reconcile against the total the customer is
 * asked to sign.
 */
export function formatQuoteMoney(amount: number, currency: QuoteCurrency): string {
    return `${symbolOf(currency)}${amount.toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

/**
 * Abbreviated form used where space is tight: rep cards, the stage strip and
 * the pipeline's value column.
 *
 * Rolls over at each thousand so the number of digits stays roughly constant:
 * "$740", "$51.8k", "KSh 6.7M". Without the millions step, KES amounts (129x
 * their USD equivalent) read as "KSh 6713.3k", which is longer than the plain
 * number it was meant to shorten.
 */
export function formatDeskMoneyCompact(
    amount: number,
    currency: QuoteCurrency = DEFAULT_DESK_CURRENCY
): string {
    const symbol = symbolOf(currency);
    const magnitude = Math.abs(amount);

    if (magnitude >= 1_000_000_000) return `${symbol}${(amount / 1_000_000_000).toFixed(1)}B`;
    if (magnitude >= 1_000_000) return `${symbol}${(amount / 1_000_000).toFixed(1)}M`;
    if (magnitude >= 1_000) return `${symbol}${(amount / 1_000).toFixed(1)}k`;
    return `${symbol}${Math.round(amount)}`;
}
