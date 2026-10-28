/**
 * My preferences — how the app looks and behaves for you.
 *
 * Preferences follow you into every organisation and change only your
 * screen: documents, exports and emails always use the organisation's
 * settings. Your organisation decides whether your own locale and time zone
 * apply; where it does not, the page shows its value instead.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { Trash, UploadCloud } from "lucide-react";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { Controller, useForm } from "react-hook-form";

import {
  FieldLabel,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { Avatar } from "@/components/ui/Avatar";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/LoadingState";
import { Select } from "@/components/ui/Select";
import { Toggle } from "@/components/ui/Toggle";
import { useAuth } from "@/hooks/auth-context";
import { useOrganisation } from "@/hooks/organisation-context";
import { useAvatarUrl } from "@/hooks/useAvatarUrl";
import { useModuleEnabled } from "@/hooks/useModuleAccess";
import { applyFieldErrors } from "@/hooks/useSettingsSection";
import { ACCEPTED_IMAGE_TYPES } from "@/lib/constants";
import { useUnsavedChanges } from "@/lib/unsaved-changes";
import {
  LANDING_PAGE_LABELS,
  LOCALE_OPTIONS,
  timeZoneOptions,
} from "@/lib/locale-options";
import {
  getPreferences,
  removeAvatar,
  savePreferences,
  updateProfile,
  uploadAvatar,
  type PreferencesState,
  type UserPreferences,
} from "@/services/settingsApi";
import {
  preferencesSchema,
  profileSchema,
  type PreferencesFormData,
  type ProfileFormData,
} from "@/validations/settingsSchema";

const TEXT_SIZES = [100, 110, 125, 150] as const;
const ROWS = [10, 20, 50, 100] as const;

const CLOCK_OPTIONS = [
  { value: "organisation", label: "Organisation default" },
  { value: "12h", label: "12-hour (2:30 pm)" },
  { value: "24h", label: "24-hour (14:30)" },
] as const;

const toForm = (value: UserPreferences): PreferencesFormData => ({
  ...value,
  locale: value.locale ?? "",
  timeZone: value.timeZone ?? "",
  defaultOrganisationId: value.defaultOrganisationId ?? "",
});

export default function PreferencesPage() {
  const { context, refresh } = useOrganisation();
  const organisations = context?.organisations ?? [];
  const [state, setState] = useState<PreferencesState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seeded = useRef(false);

  /*
   * Only offer a notification this person can actually receive -- a switch
   * that silently does nothing is worse than no switch.
   *
   * Deals live in the Sales Desk, and the assignment email links into its
   * pipeline, so without that module there is nothing to be assigned.
   * The overdue digest goes to recipients(..., (ADMIN, MANAGER)) in
   * invoices/service.py, so a member would never receive one. user.role is
   * the membership role for the organisation in the token (ADR-0015), which
   * is the same role the digest filters on.
   */
  const { user } = useAuth();
  const salesDeskEnabled = useModuleEnabled("sales_desk");
  const role = user?.role?.toLowerCase();
  const receivesOverdue = role === "admin" || role === "manager";
  const showNotifications = salesDeskEnabled || receivesOverdue;

  const {
    handleSubmit,
    reset,
    control,
    setError: setFieldError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<PreferencesFormData>({
    resolver: zodResolver(preferencesSchema),
    defaultValues: {
      locale: "",
      timeZone: "",
      textSize: 100,
      reducedMotion: false,
      density: "comfortable",
      rowsPerPage: 10,
      landingPage: "/dashboard",
      defaultOrganisationId: "",
      clock: "organisation",
      sidebarCollapsed: false,
      notifyDealAssigned: true,
      notifyInvoiceOverdue: true,
    },
  });
  useUnsavedChanges(isDirty);

  useEffect(() => {
    getPreferences()
      .then((next) => {
        setState(next);
        if (!seeded.current) {
          seeded.current = true;
          reset(toForm(next.value));
        }
      })
      .catch((err) =>
        setLoadError(err instanceof Error ? err.message : "Your preferences could not be loaded.")
      );
  }, [reset]);

  if (!state) {
    return loadError ? (
      <p className="text-sm text-red-700">{loadError}</p>
    ) : (
      <LoadingState message="Loading your preferences..." />
    );
  }

  const onSubmit = async (data: PreferencesFormData) => {
    setError(null);
    try {
      const next = await savePreferences({
        ...data,
        locale: data.locale || null,
        timeZone: data.timeZone || null,
        defaultOrganisationId: data.defaultOrganisationId || null,
      });
      setState(next);
      reset(toForm(next.value));
      await refresh(); // apply to this screen at once
      setSaved(true);
    } catch (err) {
      setError(
        applyFieldErrors(err, setFieldError, [
          "locale",
          "timeZone",
          "textSize",
          "reducedMotion",
          "density",
          "rowsPerPage",
          "landingPage",
          "defaultOrganisationId",
          "clock",
          "sidebarCollapsed",
          "notifyDealAssigned",
          "notifyInvoiceOverdue",
        ])
      );
    }
  };

  const orgLocale =
    LOCALE_OPTIONS.find((o) => o.value === state.organisation.locale)?.label ??
    state.organisation.locale;

  return (
    <div className="max-w-3xl flex flex-col gap-8">
    <ProfileSection />
    <form
      onSubmit={handleSubmit(onSubmit)}
      onChange={() => setSaved(false)}
      noValidate
      className="flex flex-col gap-8"
    >
      <SettingsSection
        title="Language and time"
        description="For your screen only. Documents and reports always use your organisation's settings."
      >
        <FieldLabel
          label="Locale"
          hint={
            state.locked.locale
              ? `Your organisation uses ${orgLocale} for everyone.`
              : "Decides separators and month names on your screen."
          }
        >
          <Controller
            control={control}
            name="locale"
            render={({ field }) => (
              <Select
                {...field}
                disabled={state.locked.locale}
                options={[
                { value: "", label: `Organisation default (${orgLocale})` },
                ...LOCALE_OPTIONS,
                ]}
                error={errors.locale?.message}
              />
            )}
          />
        </FieldLabel>
        <FieldLabel
          label="Time zone"
          hint={
            state.locked.timeZone
              ? `Your organisation uses ${state.organisation.timeZone} for everyone.`
              : "Used for times shown on your screen, such as the settings history."
          }
        >
          <Controller
            control={control}
            name="timeZone"
            render={({ field }) => (
              <Select
                {...field}
                disabled={state.locked.timeZone}
                searchable
                options={[
                { value: "", label: `Organisation default (${state.organisation.timeZone})` },
                ...timeZoneOptions(state.value.timeZone ?? undefined),
                ]}
                error={errors.timeZone?.message}
              />
            )}
          />
        </FieldLabel>
        <FieldLabel label="Clock" hint="12- or 24-hour times on your screen.">
          <Controller
            control={control}
            name="clock"
            render={({ field }) => <Select {...field} options={CLOCK_OPTIONS} />}
          />
        </FieldLabel>
      </SettingsSection>

      <SettingsSection title="Display" description="How the app looks for you.">
        <FieldLabel label="Text size" hint="Scales all text and spacing.">
          <Controller
            control={control}
            name="textSize"
            render={({ field }) => (
              <Select
                name={field.name}
                value={String(field.value)}
                onChange={(e) => field.onChange(Number(e.target.value))}
                options={TEXT_SIZES.map((size) => ({ value: String(size), label: `${size}%` }))}
              />
            )}
          />
        </FieldLabel>
        <FieldLabel label="Table density" hint="Compact fits more rows on screen.">
          <Controller
            control={control}
            name="density"
            render={({ field }) => (
              <Select
                {...field}
                options={[
                { value: "comfortable", label: "Comfortable" },
                { value: "compact", label: "Compact" },
                ]}
              />
            )}
          />
        </FieldLabel>
        <Controller
          control={control}
          name="reducedMotion"
          render={({ field }) => (
            <Toggle
              checked={field.value}
              onChange={field.onChange}
              label="Reduce motion (turn off animations and transitions)"
            />
          )}
        />
        <Controller
          control={control}
          name="sidebarCollapsed"
          render={({ field }) => (
            <Toggle
              checked={field.value}
              onChange={field.onChange}
              label="Keep the sidebar collapsed"
            />
          )}
        />
      </SettingsSection>

      <SettingsSection title="Working" description="Where you start and how lists open.">
        <FieldLabel label="Landing page" hint="Where you arrive after signing in.">
          <Controller
            control={control}
            name="landingPage"
            render={({ field }) => (
              <Select
                {...field}
                options={state.landingPages.map((path) => ({
                value: path,
                label: LANDING_PAGE_LABELS[path] ?? path,
                }))}
              />
            )}
          />
        </FieldLabel>
        <FieldLabel label="Rows per page" hint="How many rows lists show when they open.">
          <Controller
            control={control}
            name="rowsPerPage"
            render={({ field }) => (
              <Select
                name={field.name}
                value={String(field.value)}
                onChange={(e) => field.onChange(Number(e.target.value))}
                options={ROWS.map((rows) => ({ value: String(rows), label: String(rows) }))}
              />
            )}
          />
        </FieldLabel>
        {organisations.length > 1 && (
          <FieldLabel
            label="Default organisation"
            hint="The organisation opened when you sign in. Leave on ask to choose each time."
          >
            <Controller
              control={control}
              name="defaultOrganisationId"
              render={({ field }) => (
                <Select
                  {...field}
                  options={[
                    { value: "", label: "Ask me each time" },
                    ...organisations.map((o) => ({ value: o.id, label: o.name })),
                  ]}
                />
              )}
            />
          </FieldLabel>
        )}
      </SettingsSection>

      {showNotifications && (
      <SettingsSection
        title="Email notifications"
        description="Email sent to you by the app. Your organisation's other email is not affected."
      >
        {salesDeskEnabled && (
        <Controller
          control={control}
          name="notifyDealAssigned"
          render={({ field }) => (
            <Toggle
              checked={field.value}
              onChange={field.onChange}
              label="Email me when a deal is assigned to me"
            />
          )}
        />
        )}
        {receivesOverdue && (
        <Controller
          control={control}
          name="notifyInvoiceOverdue"
          render={({ field }) => (
            <Toggle
              checked={field.value}
              onChange={field.onChange}
              label="Email me when an invoice becomes overdue"
            />
          )}
        />
        )}
      </SettingsSection>
      )}

      <SaveRow saving={isSubmitting} saved={saved} error={error} label="Save preferences" />
    </form>
    </div>
  );
}

/** Name and picture: saved on their own, not with the preferences below. */
function ProfileSection() {
  const { user, updateUser } = useAuth();
  const { context, refresh } = useOrganisation();
  const avatarUrl = useAvatarUrl();
  const fileInput = useRef<HTMLInputElement>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [imageError, setImageError] = useState<string | null>(null);
  const [busyImage, setBusyImage] = useState(false);

  const {
    register,
    handleSubmit,
    reset,
    setError: setFieldError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<ProfileFormData>({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      firstName: context?.user.firstName ?? "",
      lastName: context?.user.lastName ?? "",
    },
  });
  useUnsavedChanges(isDirty);

  const fullName = `${context?.user.firstName ?? ""} ${context?.user.lastName ?? ""}`.trim();

  const onSubmit = async (data: ProfileFormData) => {
    setError(null);
    try {
      const next = await updateProfile(data.firstName.trim(), data.lastName.trim());
      updateUser({ first_name: next.user.firstName, last_name: next.user.lastName });
      reset({ firstName: next.user.firstName, lastName: next.user.lastName });
      await refresh();
      setSaved(true);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, ["firstName", "lastName"]));
    }
  };

  const runImage = async (action: () => Promise<unknown>) => {
    setImageError(null);
    setBusyImage(true);
    try {
      await action();
      await refresh();
    } catch (err) {
      setImageError(err instanceof Error ? err.message : "Failed to update your picture.");
    } finally {
      setBusyImage(false);
    }
  };

  const pickFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) await runImage(() => uploadAvatar(file));
  };

  return (
    <>
      <form
        onSubmit={handleSubmit(onSubmit)}
        onChange={() => setSaved(false)}
        noValidate
        className="flex flex-col gap-8"
      >
        <SettingsSection title="Profile" description="Your name and picture, shown to the people you work with.">
          <div className="flex items-center justify-between gap-6">
            <Avatar name={fullName || (user?.email ?? "")} size={36} imageUrl={avatarUrl} color="var(--color-priori-purple)" />
            <div className="flex items-center gap-3">
              <Button type="button" variant="outline-secondary" onClick={() => fileInput.current?.click()} loading={busyImage}>
                <UploadCloud size={18} /> Upload
              </Button>
              <Button
                type="button"
                variant="outline-secondary"
                onClick={() => void runImage(removeAvatar)}
                disabled={busyImage || !avatarUrl}
              >
                <Trash size={18} /> Remove
              </Button>
            </div>
            <input ref={fileInput} type="file" accept={ACCEPTED_IMAGE_TYPES} className="hidden" onChange={pickFile} />
          </div>
          {imageError && <p className="text-sm text-red-700">{imageError}</p>}
          <div className="grid gap-5 md:grid-cols-2">
            <FieldLabel label="First name">
              <Input {...register("firstName")} error={errors.firstName?.message} wrapperClassName="bg-white" />
            </FieldLabel>
            <FieldLabel label="Last name">
              <Input {...register("lastName")} error={errors.lastName?.message} wrapperClassName="bg-white" />
            </FieldLabel>
          </div>
        </SettingsSection>
        <SaveRow saving={isSubmitting} saved={saved} error={error} label="Save profile" />
      </form>
    </>
  );
}
