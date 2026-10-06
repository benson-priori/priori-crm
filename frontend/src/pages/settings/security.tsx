/**
 * Settings › Security — sign-in rules for everyone in the organisation
 * (admins only).
 *
 * - Session length: how long a sign-in lasts before signing in again. It
 *   cannot exceed what this deployment allows.
 * - Idle sign-out: sign out after this long without using the app.
 * - Password length: the shortest password a member may set.
 * - Invitation domains: the email domains admins may invite; empty allows
 *   any. People already in the organisation are not affected.
 *
 * Session rules apply at each person's next sign-in or token refresh.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import {
  FieldLabel,
  ReadOnlyNotice,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/LoadingState";
import { applyFieldErrors, useSettingsSection } from "@/hooks/useSettingsSection";
import { useUnsavedChanges } from "@/lib/unsaved-changes";
import type { SecuritySettings } from "@/services/settingsApi";
import { securitySchema, type SecurityFormData } from "@/validations/settingsSchema";

const FIELDS = [
  "sessionMaxHours",
  "idleTimeoutMinutes",
  "minPasswordLength",
  "invitationDomains",
] as const;

function toForm(value: SecuritySettings): SecurityFormData {
  return {
    sessionMaxHours: value.sessionMaxHours,
    idleTimeoutMinutes: value.idleTimeoutMinutes == null ? "" : String(value.idleTimeoutMinutes),
    minPasswordLength: value.minPasswordLength,
    invitationDomains: value.invitationDomains.join("\n"),
  };
}

function fromForm(data: SecurityFormData): Partial<SecuritySettings> {
  return {
    sessionMaxHours: data.sessionMaxHours,
    idleTimeoutMinutes: data.idleTimeoutMinutes === "" ? null : Number(data.idleTimeoutMinutes),
    minPasswordLength: data.minPasswordLength,
    invitationDomains: data.invitationDomains
      .split(/[\s,]+/)
      .map((domain) => domain.trim().toLowerCase().replace(/^@/, ""))
      .filter(Boolean),
  };
}

function hoursLabel(hours: number): string {
  if (hours % 24 === 0) {
    const days = hours / 24;
    return `${days} day${days === 1 ? "" : "s"}`;
  }
  return `${hours} hour${hours === 1 ? "" : "s"}`;
}

export default function SecuritySettingsPage() {
  const { section, loading, loadError, save } = useSettingsSection("security");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const seeded = useRef(false);

  const {
    register,
    handleSubmit,
    reset,
    setError: setFieldError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<SecurityFormData>({ resolver: zodResolver(securitySchema) });
  useUnsavedChanges(isDirty);

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset(toForm(section.value));
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading security settings..." />;
  if (!section) {
    return <p className="text-sm text-red-700">{loadError ?? "Security settings could not be loaded."}</p>;
  }
  const canEdit = section.canEdit;
  // The deployment's own limit is the default: a session cannot outlast it.
  const deploymentLimit = section.defaults.sessionMaxHours;

  const onSubmit = async (data: SecurityFormData) => {
    setError(null);
    try {
      const next = await save(fromForm(data), note);
      reset(toForm(next.value));
      setNote("");
      setSaved(true);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, FIELDS));
    }
  };

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      onChange={() => setSaved(false)}
      noValidate
      className="max-w-3xl flex flex-col gap-8"
    >
      <SettingsSection
        title="Sessions"
        description="Apply at each person's next sign-in or refresh; nobody is signed out when you save."
      >
        <div className="grid gap-5 md:grid-cols-2">
          <FieldLabel
            label="Sign in again after"
            hint={`At most ${hoursLabel(deploymentLimit)}, this deployment's limit.`}
          >
            <Input
              {...register("sessionMaxHours", { valueAsNumber: true })}
              type="number"
              min={1}
              max={deploymentLimit}
              step={1}
              suffix="hours"
              disabled={!canEdit}
              error={errors.sessionMaxHours?.message}
            />
          </FieldLabel>
          <FieldLabel
            label="Sign out when idle for"
            hint="Leave empty to stay signed in while the session lasts. 30 minutes to 7 days."
          >
            <Input
              {...register("idleTimeoutMinutes")}
              inputMode="numeric"
              suffix="minutes"
              placeholder="Off"
              disabled={!canEdit}
              error={errors.idleTimeoutMinutes?.message}
            />
          </FieldLabel>
        </div>
      </SettingsSection>

      <SettingsSection title="Passwords">
        <div className="md:w-1/2">
          <FieldLabel
            label="Shortest password"
            hint="Applies when someone sets or resets a password. At least 8."
          >
            <Input
              {...register("minPasswordLength", { valueAsNumber: true })}
              type="number"
              min={8}
              max={64}
              step={1}
              suffix="characters"
              disabled={!canEdit}
              error={errors.minPasswordLength?.message}
            />
          </FieldLabel>
        </div>
      </SettingsSection>

      <SettingsSection
        title="Invitations"
        description="Admins can only invite email addresses at these domains. Leave empty to allow any."
      >
        <label className="flex flex-col gap-1.5">
          <span className="text-sm font-semibold text-gray-800">Allowed domains</span>
          <textarea
            {...register("invitationDomains")}
            rows={4}
            placeholder={"example.com\nexample.co.ke"}
            disabled={!canEdit}
            className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm outline-none focus:border-priori-purple resize-y disabled:bg-gray-50 disabled:text-gray-500"
          />
          <span className="text-xs text-gray-500">One per line, up to 20.</span>
          {errors.invitationDomains && (
            <span className="text-xs text-red-500">{errors.invitationDomains.message}</span>
          )}
        </label>
      </SettingsSection>

      {canEdit ? (
        <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
      ) : (
        <ReadOnlyNotice>Only an admin can change security settings.</ReadOnlyNotice>
      )}
    </form>
  );
}
