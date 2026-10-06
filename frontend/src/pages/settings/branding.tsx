/**
 * Settings › Branding — how the organisation is named and pictured.
 *
 * Display name (app, tab title, email subjects), email sender name, the logo
 * printed on documents and shown in the sidebar, and the app icon shown in
 * the browser tab. Colours have their own tab.
 *
 * Issued documents keep the header they were issued with; only live
 * documents and the app follow a change.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { Trash, UploadCloud } from "lucide-react";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { useForm } from "react-hook-form";

import {
  FieldLabel,
  ReadOnlyNotice,
  SaveRow,
  SettingsSection,
} from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/LoadingState";
import { useCanEditOwner } from "@/hooks/auth-context";
import { useOrganisation } from "@/hooks/organisation-context";
import { useOwnerProfile } from "@/hooks/owner-profile-context";
import { applyFieldErrors, useSettingsSection } from "@/hooks/useSettingsSection";
import { ACCEPTED_IMAGE_TYPES } from "@/lib/constants";
import { removeAppIcon, uploadAppIcon } from "@/services/settingsApi";
import { brandingSchema, type BrandingFormData } from "@/validations/settingsSchema";

const ICON_TYPES = ".png,.jpg,.jpeg,.webp";

export default function BrandingSettingsPage() {
  const { section, settings, setSettings, loading, loadError, save } =
    useSettingsSection("branding");
  const { profile, logoUrl, uploadLogo, removeLogo } = useOwnerProfile();
  const { iconUrl, refresh } = useOrganisation();
  // The logo keeps its existing rule (managers and admins, like /owner/logo).
  const canEditLogo = useCanEditOwner();

  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [imageError, setImageError] = useState<string | null>(null);
  const [busyImage, setBusyImage] = useState<"logo" | "icon" | null>(null);
  const [note, setNote] = useState("");
  const seeded = useRef(false);
  const logoInput = useRef<HTMLInputElement>(null);
  const iconInput = useRef<HTMLInputElement>(null);

  const {
    register,
    handleSubmit,
    reset,
    setError: setFieldError,
    formState: { errors, isSubmitting },
  } = useForm<BrandingFormData>({
    resolver: zodResolver(brandingSchema),
    defaultValues: { displayName: "", emailSenderName: "" },
  });

  useEffect(() => {
    if (section && !seeded.current) {
      seeded.current = true;
      reset({
        displayName: section.value.displayName ?? "",
        emailSenderName: section.value.emailSenderName ?? "",
      });
    }
  }, [section, reset]);

  if (loading && !section) return <LoadingState message="Loading branding..." />;
  if (!section) {
    return <p className="text-sm text-red-700">{loadError ?? "Branding could not be loaded."}</p>;
  }
  const canEdit = section.canEdit;
  const businessName = profile?.fullName ?? "your business name";

  const onSubmit = async (data: BrandingFormData) => {
    setError(null);
    try {
      await save(
        {
          displayName: data.displayName.trim() || null,
          emailSenderName: data.emailSenderName.trim() || null,
        },
        note
      );
      setNote("");
      setSaved(true);
    } catch (err) {
      setError(applyFieldErrors(err, setFieldError, ["displayName", "emailSenderName"]));
    }
  };

  const runImage = async (kind: "logo" | "icon", action: () => Promise<unknown>) => {
    setImageError(null);
    setBusyImage(kind);
    try {
      await action();
      await refresh();
    } catch (err) {
      setImageError(err instanceof Error ? err.message : `Failed to update the ${kind}.`);
    } finally {
      setBusyImage(null);
    }
  };

  const pickFile =
    (kind: "logo" | "icon") => async (e: ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      e.target.value = "";
      if (!file) return;
      if (kind === "logo") {
        await runImage("logo", () => uploadLogo(file));
      } else {
        await runImage("icon", async () => setSettings(await uploadAppIcon(file)));
      }
    };

  return (
    <div className="max-w-3xl flex flex-col gap-8">
      <form
        onSubmit={handleSubmit(onSubmit)}
        onChange={() => setSaved(false)}
        noValidate
        className="flex flex-col gap-8"
      >
        <SettingsSection
          title="Names"
          description="How your organisation is named in the app and in email."
        >
          <FieldLabel
            label="Display name"
            hint={`Shown in the sidebar, the browser tab and email subjects. Leave empty to use ${businessName}.`}
          >
            <Input
              {...register("displayName")}
              placeholder={businessName}
              disabled={!canEdit}
              error={errors.displayName?.message}
              wrapperClassName="bg-white"
            />
          </FieldLabel>
          <FieldLabel
            label="Email sender name"
            hint="The name people see on email from the app. Leave empty to use the display name."
          >
            <Input
              {...register("emailSenderName")}
              placeholder="Same as the display name"
              disabled={!canEdit}
              error={errors.emailSenderName?.message}
              wrapperClassName="bg-white"
            />
          </FieldLabel>
        </SettingsSection>
        {canEdit ? (
          <SaveRow saving={isSubmitting} saved={saved} error={error} note={note} onNoteChange={setNote} />
        ) : (
          <ReadOnlyNotice>Only an admin can change the organisation's branding.</ReadOnlyNotice>
        )}
      </form>

      <SettingsSection
        title="Logo"
        description="Printed on live quotes, invoices and purchase orders, and shown in the sidebar. Issued documents keep the logo they were issued with."
      >
        <ImageRow
          imageUrl={logoUrl}
          alt={`${profile?.fullName ?? "Organisation"} logo`}
          emptyLabel="No logo"
          busy={busyImage === "logo"}
          canEdit={canEditLogo}
          onUpload={() => logoInput.current?.click()}
          onRemove={() => runImage("logo", removeLogo)}
        />
        <input ref={logoInput} type="file" accept={ACCEPTED_IMAGE_TYPES} className="hidden" onChange={pickFile("logo")} />
      </SettingsSection>

      <SettingsSection
        title="App icon"
        description="Shown in the browser tab for everyone in your organisation. PNG, JPEG or WebP, ideally square."
      >
        <ImageRow
          imageUrl={iconUrl}
          alt="App icon"
          emptyLabel={settings?.hasIcon ? "Loading…" : "The standard icon"}
          busy={busyImage === "icon"}
          canEdit={canEdit}
          square
          onUpload={() => iconInput.current?.click()}
          onRemove={() => runImage("icon", async () => setSettings(await removeAppIcon()))}
        />
        <input ref={iconInput} type="file" accept={ICON_TYPES} className="hidden" onChange={pickFile("icon")} />
      </SettingsSection>

      {imageError && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {imageError}
        </p>
      )}
    </div>
  );
}

function ImageRow({
  imageUrl,
  alt,
  emptyLabel,
  busy,
  canEdit,
  square,
  onUpload,
  onRemove,
}: Readonly<{
  imageUrl: string | null;
  alt: string;
  emptyLabel: string;
  busy: boolean;
  canEdit: boolean;
  square?: boolean;
  onUpload: () => void;
  onRemove: () => void;
}>) {
  return (
    <div className="flex items-center justify-between gap-6">
      {imageUrl ? (
        <img src={imageUrl} alt={alt} className={square ? "h-12 w-12 object-contain" : "max-h-12 w-auto"} />
      ) : (
        <p className="h-12 flex items-center text-gray-400 text-sm">{emptyLabel}</p>
      )}
      {canEdit && (
        <div className="flex items-center gap-3">
          <Button type="button" variant="outline-secondary" onClick={onUpload} loading={busy}>
            <UploadCloud size={18} /> Upload
          </Button>
          <Button type="button" variant="outline-secondary" onClick={onRemove} disabled={busy || !imageUrl}>
            <Trash size={18} /> Remove
          </Button>
        </div>
      )}
    </div>
  );
}
