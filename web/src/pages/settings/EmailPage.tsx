import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { ImagePicker } from "@/components/ui/ImagePicker";
import { Input, Textarea } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useIconUrl } from "@/hooks/useContextImages";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { emailSchema } from "@/lib/settings/schemas";
import type { SettingsValue } from "@/lib/settings/values";
import { useOrganisation } from "@/providers/organisation-context";
import { useSettings } from "@/providers/settings-context";
import { removeIcon, uploadIcon } from "@/services/settings";

const toForm = (value: SettingsValue<"branding">) => ({
  displayName: value.displayName ?? "",
  emailSenderName: value.emailSenderName ?? "",
  supportEmail: value.supportEmail ?? "",
  emailFooter: value.emailFooter ?? "",
  termsUrl: value.termsUrl ?? "",
  privacyUrl: value.privacyUrl ?? "",
});

export default function EmailPage() {
  const { context } = useOrganisation();
  const state = useSettingsForm("branding", {
    schema: emailSchema,
    toForm,
    toValue: (values) => values,
  });
  const { form, canEdit } = state;

  return (
    <>
      <PageHeader
        title="Name and email"
        description="How the organisation is named in the app, and in the email it sends"
      />
      <div className="flex flex-col gap-4">
        <AppIcon canEdit={canEdit} />
        <SettingsForm state={state}>
          <Card title="Names">
            <FieldGrid>
              <FormField
                form={form}
                name="displayName"
                label="Name in the app"
                hint={`In the menu and in email subjects. Empty uses ${context.organisation.name}.`}
              >
                {(control) => <Input {...control} />}
              </FormField>
              <FormField
                form={form}
                name="emailSenderName"
                label="Email sender name"
                hint="Who email from the app is from. Empty uses the name in the app."
              >
                {(control) => <Input {...control} />}
              </FormField>
            </FieldGrid>
          </Card>
          <Card
            title="Below every email"
            description="What people see at the end of email from the app, and where they can reach you"
          >
            <FieldGrid>
              <FormField form={form} name="supportEmail" label="Support email">
                {(control) => <Input {...control} type="email" />}
              </FormField>
              <FormField form={form} name="emailFooter" label="Footer text">
                {(control) => <Textarea {...control} />}
              </FormField>
              <FormField form={form} name="termsUrl" label="Link to your terms">
                {(control) => (
                  <Input {...control} inputMode="url" placeholder="https://" />
                )}
              </FormField>
              <FormField
                form={form}
                name="privacyUrl"
                label="Link to your privacy notice"
              >
                {(control) => (
                  <Input {...control} inputMode="url" placeholder="https://" />
                )}
              </FormField>
            </FieldGrid>
          </Card>
        </SettingsForm>
      </div>
    </>
  );
}

/** Saved on its own, at once. */
function AppIcon({ canEdit }: { canEdit: boolean }) {
  const { settings, refresh } = useSettings();
  const url = useIconUrl();
  const then = (action: Promise<unknown>) => action.then(refresh);
  return (
    <Card title="App icon" description="Shown in the browser tab for everyone here">
      <ImagePicker
        name="icon"
        present={settings.hasIcon}
        maxKilobytes={10 * 1024}
        hint="A square PNG, JPEG or WebP image, up to 10 MB"
        disabled={!canEdit}
        preview={
          url ? (
            <img
              src={url}
              alt=""
              className="size-10 rounded-lg object-contain ring-1 ring-line"
            />
          ) : (
            <span className="text-sm text-muted">No icon</span>
          )
        }
        onUpload={(file) => then(uploadIcon(file))}
        onRemove={() => then(removeIcon())}
      />
    </Card>
  );
}
