/**
 * Organisation settings, the session context, personal preferences and
 * organisation members.
 *
 * See docs/plans/organisation-settings-preferences-switcher.md. Every save
 * returns the saved state; the settings version moves and every open tab
 * refetches the session context (lib/api.ts → OrganisationProvider).
 */
import {
  apiDelete,
  apiDownload,
  apiGet,
  apiPatch,
  apiPost,
  apiPut,
  apiUploadPut,
} from "@/lib/api";
import type { CurrencyDisplay, DateStyle } from "@/lib/formats";

// Sections

export interface BrandingSettings {
  displayName: string | null;
  emailSenderName: string | null;
  /** Printed at the foot of every email the organisation sends. */
  emailFooter: string | null;
  supportEmail: string | null;
  termsUrl: string | null;
  privacyUrl: string | null;
}

export interface ColourSettings {
  primary: string;
  secondary: string;
  accent: string;
  documentHeader: string | null;
  documentAccent: string | null;
}

export interface LocaleSettings {
  locale: string;
  timeZone: string;
  dateStyle: DateStyle;
  currencyDisplay: CurrencyDisplay;
  allowLocaleOverride: boolean;
  allowTimeZoneOverride: boolean;
  clock: "locale" | "12h" | "24h";
  firstDayOfWeek: FirstDayOfWeek;
  /** 1 = January. "This quarter" and "This year" count from it. */
  fiscalYearStartMonth: number;
}

export type FirstDayOfWeek = "monday" | "sunday" | "saturday";

export type PaymentTerms = "On receipt" | "14 days" | "30 days" | "45 days" | "60 days";
export type TaxTreatment = "VAT 16%" | "Zero-rated (export)" | "Exempt";

/** What a new customer's billing profile starts with in one currency. */
export interface BillingDefaults {
  paymentTerms: PaymentTerms;
  taxTreatment: TaxTreatment;
  /** Decimal string, in the profile's own currency. */
  creditLimit: string;
}

export type ReportingCurrency = "KES" | "USD";

/** The exchange rate (shillings per 1 USD, decimal string) and new-customer billing defaults. */
export interface MoneySettings {
  kesPerUsd: string;
  ratesAsOf: string | null;
  usdBilling: BillingDefaults;
  kesBilling: BillingDefaults;
  /** What statements, reports and the dashboard open in. */
  reportingCurrency: ReportingCurrency;
}

/** What new documents start with; existing documents keep theirs. */
export interface DocumentSettings {
  invoiceDueDays: number;
  quoteValidDays: number;
  expenseDueDays: number;
  invoicePrefix: string;
  quotePrefix: string;
  expensePrefix: string;
  purchaseOrderPrefix: string;
  invoiceTerms: string | null;
  quoteTerms: string | null;
  purchaseOrderTerms: string | null;
  invoiceMessage: string | null;
  quoteMessage: string | null;
  purchaseOrderMessage: string | null;
  /** ISO 3166-1 alpha-2; picks the tax reference label documents print. */
  jurisdiction: string;
}

export type DealStageKey = "activation" | "qualification" | "proposal_quote" | "negotiation";

export interface SalesDeskSettings {
  /** Stage -> chance of winning, a decimal string from 0 to 1. */
  stageProbabilities: Record<DealStageKey, string>;
  /** Currency -> yearly quota of reps without their own, decimal string. */
  defaultRepQuota: Record<string, string>;
  /** Rep (user id) -> currency -> yearly quota, decimal string. */
  repQuotas: Record<string, Record<string, string>>;
  /** Decimal string, percentage points off the monthly price when billed annually. */
  annualBillingDiscountPct: string;
  onboardingTasks: string[];
  /** Moves each time the tasks change; set by the server. */
  onboardingTemplateVersion: number;
}

export interface SecuritySettings {
  sessionMaxHours: number;
  /** Null: no idle sign-out. */
  idleTimeoutMinutes: number | null;
  minPasswordLength: number;
  /** Empty: any domain may be invited. */
  invitationDomains: string[];
}

export interface SectionValues {
  branding: BrandingSettings;
  colours: ColourSettings;
  locale: LocaleSettings;
  money: MoneySettings;
  documents: DocumentSettings;
  sales_desk: SalesDeskSettings;
  security: SecuritySettings;
}

export type SectionKey = keyof SectionValues;

export interface SettingsSection<K extends SectionKey = SectionKey> {
  key: K;
  title: string;
  value: SectionValues[K];
  defaults: SectionValues[K];
  canEdit: boolean;
}

export interface OrganisationSettings {
  settingsVersion: number;
  sections: SettingsSection[];
  hasLogo: boolean;
  hasIcon: boolean;
}

export function getSettings(): Promise<OrganisationSettings> {
  return apiGet<OrganisationSettings>("settings");
}

/** Save one section; fields left out keep their current values. */
export function saveSettingsSection<K extends SectionKey>(
  key: K,
  value: Partial<SectionValues[K]>,
  note?: string
): Promise<SettingsSection<K>> {
  return apiPut<SettingsSection<K>>(`settings/${key}`, { value, note: note || null });
}

export function uploadAppIcon(file: File): Promise<OrganisationSettings> {
  const form = new FormData();
  form.append("file", file);
  return apiUploadPut<OrganisationSettings>("settings/branding/icon", form);
}

export function removeAppIcon(): Promise<OrganisationSettings> {
  return apiDelete<OrganisationSettings>("settings/branding/icon");
}

/** The icon needs the bearer token, so it is fetched as a Blob (see fetchOwnerLogo). */
export function fetchAppIcon(revision?: string): Promise<Blob> {
  return apiDownload("settings/branding/icon", revision ? { v: revision } : undefined);
}

// History

export interface SettingsHistoryEntry {
  id: string;
  section: string;
  sectionTitle: string;
  settingsVersion: number;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  note: string | null;
  actor: { id: string; name: string } | null;
  createdAt: string;
}

export interface SettingsHistoryPage {
  items: SettingsHistoryEntry[];
  page: number;
  perPage: number;
  hasNext: boolean;
}

export function getSettingsHistory(page = 1, perPage = 25): Promise<SettingsHistoryPage> {
  return apiGet<SettingsHistoryPage>("settings/history", { page, perPage });
}

// Preferences

export interface UserPreferences {
  locale: string | null;
  timeZone: string | null;
  textSize: number;
  reducedMotion: boolean;
  density: "comfortable" | "compact";
  rowsPerPage: 10 | 20 | 50 | 100;
  landingPage: string;
  /** The organisation sign-in opens when you belong to several. */
  defaultOrganisationId: string | null;
  clock: "organisation" | "12h" | "24h";
  sidebarCollapsed: boolean;
  notifyDealAssigned: boolean;
  notifyInvoiceOverdue: boolean;
}

/** One of the person's organisations, as the switcher lists it. */
export interface OrganisationMembership {
  id: string;
  slug: string;
  name: string;
  role: MemberRole;
  current: boolean;
}

export interface PreferencesState {
  organisations: OrganisationMembership[];
  value: UserPreferences;
  defaults: UserPreferences;
  locked: { locale: boolean; timeZone: boolean };
  organisation: { locale: string; timeZone: string };
  landingPages: string[];
}

export function getPreferences(): Promise<PreferencesState> {
  return apiGet<PreferencesState>("me/preferences");
}

export function savePreferences(value: Partial<UserPreferences>): Promise<PreferencesState> {
  return apiPut<PreferencesState>("me/preferences", { value });
}

// Your profile

export function updateProfile(firstName: string, lastName: string): Promise<SessionContext> {
  return apiPut<SessionContext>("me/profile", { firstName, lastName });
}

export function uploadAvatar(file: File): Promise<SessionContext> {
  const form = new FormData();
  form.append("file", file);
  return apiUploadPut<SessionContext>("me/avatar", form);
}

export function removeAvatar(): Promise<SessionContext> {
  return apiDelete<SessionContext>("me/avatar");
}

/** Your picture needs the bearer token, so it is fetched as a Blob. */
export function fetchAvatar(revision?: string | null): Promise<Blob> {
  return apiDownload("me/avatar", revision ? { v: revision } : undefined);
}

// Session context

export interface SessionContext {
  user: {
    id: string;
    email: string;
    firstName: string;
    lastName: string;
    role: string;
    hasAvatar: boolean;
    avatarRevision: string | null;
  };
  /** Every organisation the person can switch to; `current` marks this one. */
  organisations: OrganisationMembership[];
  organisation: {
    id: string;
    slug: string;
    name: string;
    displayName: string;
    hasLogo: boolean;
    hasIcon: boolean;
    brandingRevision: string | null;
  };
  settingsVersion: number;
  branding: BrandingSettings;
  colours: ColourSettings;
  locale: LocaleSettings;
  /** Absent in a context cached before document defaults existed. */
  documents?: DocumentSettings;
  /** Absent in a context cached before money settings were in it. */
  money?: MoneySettings;
  preferences: UserPreferences;
  screen: {
    locale: string;
    timeZone: string;
    clock: "locale" | "12h" | "24h";
    firstDayOfWeek: FirstDayOfWeek;
  };
  enabledModules: Record<string, boolean>;
  reportingDate: string;
}

export function getSessionContext(): Promise<SessionContext> {
  return apiGet<SessionContext>("me/context");
}

// Members

export type MemberRole = "admin" | "manager" | "member";
export type MemberStatus = "invited" | "active" | "deactivated";

export interface Member {
  userId: string;
  email: string;
  firstName: string;
  lastName: string;
  role: MemberRole;
  status: MemberStatus;
  invitedAt: string | null;
  joinedAt: string;
  isYou: boolean;
}

export interface MembersList {
  members: Member[];
  roles: MemberRole[];
}

export interface MemberInvite {
  email: string;
  firstName: string;
  lastName: string;
  role: MemberRole;
}

export function getMembers(): Promise<MembersList> {
  return apiGet<MembersList>("organisation/members");
}

export function inviteMember(invite: MemberInvite): Promise<Member> {
  return apiPost<Member>("organisation/members", invite);
}

export function updateMember(
  userId: string,
  change: { role?: MemberRole; status?: "active" | "deactivated" }
): Promise<Member> {
  return apiPatch<Member>(`organisation/members/${userId}`, change);
}

export function resendInvitation(userId: string): Promise<Member> {
  return apiPost<Member>(`organisation/members/${userId}/resend-invitation`, {});
}

/** Take someone out of this organisation; their account and other organisations stay. */
export function removeMember(userId: string): Promise<void> {
  return apiDelete<void>(`organisation/members/${userId}`);
}
