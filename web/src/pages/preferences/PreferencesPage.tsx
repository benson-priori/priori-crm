import { useMemo, useState } from "react";

import { AccountCard } from "@/components/settings/AccountCard";
import { EditFormPanel } from "@/components/ui/EditFormPanel";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Checkbox, Input, Options, Select } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useEditForm } from "@/hooks/useEditForm";
import { useResource } from "@/hooks/useResource";
import {
  DENSITIES,
  landingName,
  PERSONAL_CLOCKS,
  preferencesSchema,
  ROWS_PER_PAGE,
  TEXT_SIZES,
  type PreferencesInput,
} from "@/lib/preferences";
import { landingSection } from "@/lib/sections";
import { changedFields, settingsField } from "@/lib/settings/changes";
import {
  LOCALES,
  optionLabel,
  timeZones,
  withCurrent,
} from "@/lib/settings/options";
import { useOrganisation } from "@/providers/organisation-context";
import {
  getPreferences,
  savePreferences,
  saveProfile,
  type Preferences,
  type PreferencesState,
} from "@/services/me";

const ZONES = timeZones();

export default function PreferencesPage() {
  const preferences = useResource("me/preferences", getPreferences);
  return (
    <>
      <PageHeader
        title="My preferences"
        description="For you only, in every organisation you belong to. Documents, exports and reports always follow the organisation."
      />
      <div className="flex max-w-220 flex-col gap-4">
        <AccountCard />
        <ResourceView resource={preferences}>
          {(state) => (
            <PreferencesForm state={state} onSaved={preferences.setData} />
          )}
        </ResourceView>
      </div>
    </>
  );
}

interface Names {
  firstName: string;
  lastName: string;
}

const toForm = (value: Preferences & Names): PreferencesInput => ({
  ...value,
  locale: value.locale ?? "",
  timeZone: value.timeZone ?? "",
  textSize: String(value.textSize),
  rowsPerPage: String(value.rowsPerPage),
  defaultOrganisationId: value.defaultOrganisationId ?? "",
});

function PreferencesForm({
  state,
  onSaved,
}: {
  state: PreferencesState;
  onSaved: (state: PreferencesState) => void;
}) {
  const { context, can, reload } = useOrganisation();
  const { user, organisations } = context;
  const { organisation, locked, landingPages } = state;

  // The session shows a new name only once it has reloaded.
  const [names, setNames] = useState<Names>({
    firstName: user.firstName,
    lastName: user.lastName,
  });
  const saved = useMemo(() => ({ ...state.value, ...names }), [state.value, names]);

  const edit = useEditForm({
    saved,
    toForm,
    schema: preferencesSchema,
    rename: settingsField,
    save: async ({ firstName, lastName, ...values }, opened) => {
      const name = { firstName, lastName };
      if (firstName !== opened.firstName || lastName !== opened.lastName) {
        await saveProfile(name);
        setNames(name);
      }
      const changes = changedFields<Preferences>(opened, values);
      const next =
        Object.keys(changes).length > 0 ? await savePreferences(changes) : state;
      onSaved(next);
      reload();
      return { ...next.value, ...name };
    },
  });
  const { form } = edit;

  // Only email this person can get: deals are in the Sales Desk, and the
  // overdue list goes to managers and admins.
  const deals = can({ modules: ["sales_desk"] });
  const overdue = can({ modules: ["invoices"], role: "manager" });
  const organisationLocale = optionLabel(LOCALES, organisation.locale);

  return (
    <EditFormPanel edit={edit}>
      <Card title="Your name" description="Shown to the people you work with">
        <FieldGrid>
          <FormField form={form} name="firstName" label="First name" required>
            {(control) => <Input {...control} autoComplete="given-name" />}
          </FormField>
          <FormField form={form} name="lastName" label="Last name" required>
            {(control) => <Input {...control} autoComplete="family-name" />}
          </FormField>
        </FieldGrid>
      </Card>
      <Card title="Display">
        <div className="flex flex-col gap-4">
          <FieldGrid>
            <FormField form={form} name="textSize" label="Text size">
              {(control) => (
                <Select {...control}>
                  <Options options={withCurrent(TEXT_SIZES, String(state.value.textSize))} />
                </Select>
              )}
            </FormField>
            <FormField form={form} name="density" label="Row height in lists">
              {(control) => (
                <Select {...control}>
                  <Options options={DENSITIES} />
                </Select>
              )}
            </FormField>
            <FormField form={form} name="rowsPerPage" label="Rows on a page">
              {(control) => (
                <Select {...control}>
                  <Options options={ROWS_PER_PAGE} />
                </Select>
              )}
            </FormField>
            <FormField form={form} name="landingPage" label="Start on">
              {(control) => (
                <Select {...control}>
                  <Options
                    options={landingPages
                      .filter(
                        (path) =>
                          path === state.value.landingPage || can(landingSection(path))
                      )
                      .map((path) => ({ value: path, label: landingName(path) }))}
                  />
                </Select>
              )}
            </FormField>
            {organisations.length > 1 && (
              <FormField
                form={form}
                name="defaultOrganisationId"
                label="Sign in to"
              >
                {(control) => (
                  <Select {...control}>
                    <option value="">Ask me each time</option>
                    <Options
                      options={organisations.map(({ id, name }) => ({
                        value: id,
                        label: name,
                      }))}
                    />
                  </Select>
                )}
              </FormField>
            )}
          </FieldGrid>
          <Checkbox
            label="Reduce motion"
            hint="Turns off animations"
            {...form.register("reducedMotion")}
          />
        </div>
      </Card>
      <Card title="Language and time">
        <FieldGrid>
          <FormField
            form={form}
            name="locale"
            label="Language and region"
            hint={
              locked.locale
                ? `Your organisation uses ${organisationLocale} for everyone, so your choice does not count here.`
                : "Decides separators and month names"
            }
          >
            {(control) => (
              <Select {...control}>
                <option value="">As the organisation: {organisationLocale}</option>
                <Options options={withCurrent(LOCALES, state.value.locale)} />
              </Select>
            )}
          </FormField>
          <FormField
            form={form}
            name="timeZone"
            label="Time zone"
            hint={
              locked.timeZone
                ? `Your organisation uses ${organisation.timeZone} for everyone, so your choice does not count here.`
                : "For times on your screen"
            }
          >
            {(control) => (
              <Select {...control}>
                <option value="">As the organisation: {organisation.timeZone}</option>
                <Options options={withCurrent(ZONES, state.value.timeZone)} />
              </Select>
            )}
          </FormField>
          <FormField form={form} name="clock" label="Clock">
            {(control) => (
              <Select {...control}>
                <Options options={PERSONAL_CLOCKS} />
              </Select>
            )}
          </FormField>
        </FieldGrid>
      </Card>
      {(deals || overdue) && (
        <Card title="Email to you">
          <div className="flex flex-col gap-2.5">
            {deals && (
              <Checkbox
                label="When a deal is assigned to me"
                {...form.register("notifyDealAssigned")}
              />
            )}
            {overdue && (
              <Checkbox
                label="A daily list of invoices that became overdue"
                {...form.register("notifyInvoiceOverdue")}
              />
            )}
          </div>
        </Card>
      )}
    </EditFormPanel>
  );
}
