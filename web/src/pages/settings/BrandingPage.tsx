import { useState } from "react";
import { useWatch } from "react-hook-form";

import { BrandPreview } from "@/components/settings/BrandPreview";
import { ColourField } from "@/components/settings/ColourField";
import { DraftPreview } from "@/components/settings/DraftPreview";
import { EditFormPanel } from "@/components/ui/EditFormPanel";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { ImagePicker } from "@/components/ui/ImagePicker";
import { Input } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useEditForm } from "@/hooks/useEditForm";
import { useSaveSettings } from "@/hooks/useSettingsForm";
import { DOCUMENT_COLOUR_PAIRS } from "@/lib/colours";
import { settingsField } from "@/lib/settings/changes";
import { brandingSchema } from "@/lib/settings/schemas";
import type { SettingsValue } from "@/lib/settings/values";
import { useOrganisation } from "@/providers/organisation-context";
import { useOwnerProfile } from "@/providers/owner-profile-context";
import { useSettings } from "@/providers/settings-context";
import { removeLogo, uploadLogo, type OwnerProfile } from "@/services/owner";

interface Branding {
  colours: SettingsValue<"colours">;
  branding: SettingsValue<"branding">;
}

// Without document colours of their own, documents use the app's.
const toForm = ({ colours, branding }: Branding) => ({
  documentHeader: colours.documentHeader ?? colours.secondary,
  documentAccent: colours.documentAccent ?? colours.primary,
  documentName: branding.documentName ?? "",
  tagline: branding.tagline ?? "",
});

/** An app colour that was only shown is not saved as a document colour. */
const chosen = (value: string, own: string | null, shown: string) =>
  own === null && value === shown.toLowerCase() ? null : value;

export default function BrandingPage() {
  return (
    <>
      <PageHeader
        title="Document branding"
        description="The logo, colours and name on quotes, invoices and statements"
      />
      <div className="flex flex-col gap-4">
        <Logo />
        <BrandingForm />
      </div>
    </>
  );
}

function BrandingForm() {
  const { colours, branding } = useSettings().settings.sections;
  const { context } = useOrganisation();
  const { logoUrl } = useOwnerProfile();
  const saveSection = useSaveSettings();
  const [note, setNote] = useState("");

  // One object while neither section changes, as the form watches it.
  const [saved, setSaved] = useState<Branding>({
    colours: colours.value,
    branding: branding.value,
  });
  if (saved.colours !== colours.value || saved.branding !== branding.value) {
    setSaved({ colours: colours.value, branding: branding.value });
  }

  const edit = useEditForm({
    saved,
    toForm,
    schema: brandingSchema,
    rename: settingsField,
    save: async ({ documentHeader, documentAccent, ...names }, opened) => {
      const before = opened.colours;
      const next: Branding = {
        colours: await saveSection(
          "colours",
          before,
          {
            documentHeader: chosen(documentHeader, before.documentHeader, before.secondary),
            documentAccent: chosen(documentAccent, before.documentAccent, before.primary),
          },
          note
        ),
        branding: await saveSection("branding", opened.branding, names, note),
      };
      setNote("");
      return next;
    },
  });
  const { form } = edit;
  const [primary, accent, documentName, tagline] = useWatch({
    control: form.control,
    name: ["documentHeader", "documentAccent", "documentName", "tagline"],
  });
  const pick = (name: "documentHeader" | "documentAccent", colour: string) =>
    form.setValue(name, colour, { shouldDirty: true, shouldValidate: true });

  return (
    <EditFormPanel
      edit={edit}
      readOnly={colours.canEdit ? undefined : "Only an admin can change this."}
      note={{ value: note, onChange: setNote }}
    >
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_280px]">
        <div className="flex min-w-0 flex-col gap-4">
          <Card
            title="Colours"
            description="For documents only. They do not change how the app looks."
          >
            <div className="flex flex-col gap-4">
              <div role="group" aria-label="Colour pairs" className="flex flex-wrap gap-2">
                {DOCUMENT_COLOUR_PAIRS.map((pair) => (
                  <button
                    key={pair.name}
                    type="button"
                    title={pair.name}
                    aria-label={pair.name}
                    aria-pressed={primary === pair.primary && accent === pair.accent}
                    onClick={() => {
                      pick("documentHeader", pair.primary);
                      pick("documentAccent", pair.accent);
                    }}
                    className="flex gap-0.5 rounded-button border border-line-2 bg-surface p-1 hover:border-line-3 disabled:cursor-not-allowed aria-pressed:border-accent aria-pressed:ring-1 aria-pressed:ring-accent"
                  >
                    <span className="h-5.5 w-4.5 rounded-[5px]" style={{ background: pair.primary }} />
                    <span className="h-5.5 w-4.5 rounded-[5px]" style={{ background: pair.accent }} />
                  </button>
                ))}
              </div>
              <FieldGrid>
                <ColourField
                  form={form}
                  name="documentHeader"
                  label="Primary colour"
                  hint="The total, and the start of the coloured band"
                  value={primary}
                  onPick={(colour) => pick("documentHeader", colour)}
                />
                <ColourField
                  form={form}
                  name="documentAccent"
                  label="Accent colour"
                  hint="Small headings, and the end of the band"
                  value={accent}
                  onPick={(colour) => pick("documentAccent", colour)}
                />
              </FieldGrid>
            </div>
          </Card>
          <Card title="Name">
            <FieldGrid>
              <FormField
                form={form}
                name="documentName"
                label="Name on documents"
                hint="A short name beside the logo. Empty shows the logo alone, or the business name without a logo."
              >
                {(control) => <Input {...control} maxLength={60} />}
              </FormField>
              <FormField
                form={form}
                name="tagline"
                label="Tagline"
                hint="One line below the name"
              >
                {(control) => <Input {...control} maxLength={120} />}
              </FormField>
            </FieldGrid>
          </Card>
        </div>
        <Card title="Example">
          <div className="flex flex-col items-start gap-3 *:first:w-full">
            <BrandPreview
              name={documentName || context.organisation.name}
              tagline={tagline}
              logoUrl={logoUrl}
              primary={primary}
              accent={accent}
            />
            <DraftPreview />
            <p className="text-xs text-muted">
              The draft shows what is saved. Documents that were already issued
              keep the look they were issued with.
            </p>
          </div>
        </Card>
      </div>
    </EditFormPanel>
  );
}

/** Saved on its own, at once. Managers may change it too. */
function Logo() {
  const { profile, logoUrl } = useOwnerProfile();
  const { reload } = useOrganisation();
  const then = async (action: Promise<OwnerProfile>) => {
    profile.setData(await action);
    reload();
  };
  return (
    <Card title="Logo" description="On documents and in the menu">
      <ImagePicker
        name="logo"
        present={profile.data?.hasLogo ?? false}
        maxKilobytes={300}
        hint="PNG, JPEG or WebP, up to 300 KB"
        preview={
          logoUrl ? (
            <img
              src={logoUrl}
              alt="Your logo"
              className="h-14 max-w-45 rounded-lg bg-white object-contain p-1.5 ring-1 ring-line"
            />
          ) : (
            <span className="text-sm text-muted">No logo</span>
          )
        }
        onUpload={(file) => then(uploadLogo(file))}
        onRemove={() => then(removeLogo())}
      />
    </Card>
  );
}
