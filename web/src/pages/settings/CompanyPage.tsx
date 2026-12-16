import { EditFormPanel } from "@/components/ui/EditFormPanel";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Textarea } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useEditForm } from "@/hooks/useEditForm";
import { ApiError } from "@/lib/errors";
import { changedFields } from "@/lib/settings/changes";
import { companySchema } from "@/lib/settings/schemas";
import { useOrganisation } from "@/providers/organisation-context";
import { useOwnerProfile } from "@/providers/owner-profile-context";
import { saveOwnerProfile, type OwnerProfile } from "@/services/owner";

export default function CompanyPage() {
  const { profile } = useOwnerProfile();
  return (
    <>
      <PageHeader
        title="Company details"
        description="Printed on quotes, invoices, statements and purchase orders"
      />
      <ResourceView resource={profile}>
        {(data) => <CompanyForm profile={data} onSaved={profile.setData} />}
      </ResourceView>
    </>
  );
}

const toForm = (profile: OwnerProfile) => ({
  fullName: profile.fullName,
  locationWatermark: profile.locationWatermark ?? "",
  address: profile.address ?? "",
  city: profile.city ?? "",
  email: profile.email ?? "",
  phone: profile.phone ?? "",
  taxPin: profile.taxPin ?? "",
  website: profile.website ?? "",
});

/** The API says only that the name is taken, not which field it is about. */
async function save(
  ...args: Parameters<typeof saveOwnerProfile>
): Promise<OwnerProfile> {
  try {
    return await saveOwnerProfile(...args);
  } catch (error) {
    throw error instanceof ApiError && error.status === 409
      ? error.about("fullName")
      : error;
  }
}

function CompanyForm({
  profile,
  onSaved,
}: {
  profile: OwnerProfile;
  onSaved: (profile: OwnerProfile) => void;
}) {
  const { reload } = useOrganisation();
  const edit = useEditForm({
    saved: profile,
    toForm,
    schema: companySchema,
    save: async (values, opened) => {
      const next = await save({
        ...changedFields<typeof values>(opened, values),
        fullName: values.fullName,
      });
      onSaved(next);
      // The name is also in the menu.
      reload();
      return next;
    },
  });
  const { form } = edit;

  return (
    <EditFormPanel edit={edit}>
      <Card
        title="Business"
        description="Documents that were already issued keep the details they were issued with."
      >
        <FieldGrid>
          <FormField form={form} name="fullName" label="Business name" required>
            {(control) => <Input {...control} autoComplete="organization" />}
          </FormField>
          <FormField
            form={form}
            name="taxPin"
            label="KRA PIN"
            hint="A letter, nine digits and a letter, such as P051234567Q"
          >
            {(control) => <Input {...control} autoCapitalize="characters" />}
          </FormField>
          <FormField form={form} name="address" label="Address">
            {(control) => <Textarea {...control} />}
          </FormField>
          <FormField form={form} name="city" label="City">
            {(control) => <Input {...control} />}
          </FormField>
          <FormField
            form={form}
            name="locationWatermark"
            label="Location on documents"
            hint="Printed instead of the address when it is filled in"
          >
            {(control) => <Input {...control} />}
          </FormField>
        </FieldGrid>
      </Card>
      <Card title="Contact">
        <FieldGrid>
          <FormField form={form} name="phone" label="Phone">
            {(control) => <Input {...control} type="tel" autoComplete="tel" />}
          </FormField>
          <FormField form={form} name="email" label="Email">
            {(control) => <Input {...control} type="email" autoComplete="email" />}
          </FormField>
          <FormField form={form} name="website" label="Website">
            {(control) => <Input {...control} inputMode="url" />}
          </FormField>
        </FieldGrid>
      </Card>
      <p className="px-1 text-xs text-muted">
        Links to this organisation end in{" "}
        <code className="text-head">?org={profile.slug}</code>. The platform
        operator can change it.
      </p>
    </EditFormPanel>
  );
}
