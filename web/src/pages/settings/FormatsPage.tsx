import { z } from "zod";

import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Checkbox, Options, Select } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import {
  CLOCKS,
  CURRENCY_DISPLAYS,
  DATE_STYLES,
  LOCALES,
  MONTHS,
  timeZones,
  WEEK_STARTS,
  withCurrent,
} from "@/lib/settings/options";
import { SECTION_VALUES } from "@/lib/settings/values";
import { useSettings } from "@/providers/settings-context";

// Every field is a list or a checkbox; only the month comes back as text.
const schema = SECTION_VALUES.locale.extend({
  fiscalYearStartMonth: z.string().transform(Number),
});

const ZONES = timeZones();

export default function FormatsPage() {
  const { locale, timeZone } = useSettings().settings.sections.locale.value;
  const state = useSettingsForm("locale", {
    schema,
    toForm: (value) => ({
      ...value,
      fiscalYearStartMonth: String(value.fiscalYearStartMonth),
    }),
    toValue: (values) => values,
  });
  const { form } = state;

  return (
    <>
      <PageHeader
        title="Dates and formats"
        description="How dates, times and amounts are written"
      />
      <SettingsForm state={state}>
        <Card
          title="On screens, documents and exports"
          description="Documents that were already issued keep the format they were issued with."
        >
          <FieldGrid>
            <FormField form={form} name="dateStyle" label="Dates">
              {(control) => (
                <Select {...control}>
                  <Options options={DATE_STYLES} />
                </Select>
              )}
            </FormField>
            <FormField form={form} name="currencyDisplay" label="Currencies">
              {(control) => (
                <Select {...control}>
                  <Options options={CURRENCY_DISPLAYS} />
                </Select>
              )}
            </FormField>
          </FieldGrid>
        </Card>
        <Card title="Language and time">
          <FieldGrid>
            <FormField
              form={form}
              name="locale"
              label="Language and region"
              hint="Decides separators and month names on screen"
            >
              {(control) => (
                <Select {...control}>
                  <Options options={withCurrent(LOCALES, locale)} />
                </Select>
              )}
            </FormField>
            <FormField
              form={form}
              name="timeZone"
              label="Time zone"
              hint="Decides when “today” starts: for overdue invoices and for reports"
            >
              {(control) => (
                <Select {...control}>
                  <Options options={withCurrent(ZONES, timeZone)} />
                </Select>
              )}
            </FormField>
            <FormField form={form} name="clock" label="Clock">
              {(control) => (
                <Select {...control}>
                  <Options options={CLOCKS} />
                </Select>
              )}
            </FormField>
            <FormField form={form} name="firstDayOfWeek" label="Weeks start on">
              {(control) => (
                <Select {...control}>
                  <Options options={WEEK_STARTS} />
                </Select>
              )}
            </FormField>
            <FormField
              form={form}
              name="fiscalYearStartMonth"
              label="The financial year starts in"
              hint="Decides “this quarter” and “this year” in reports"
            >
              {(control) => (
                <Select {...control}>
                  <Options options={MONTHS} />
                </Select>
              )}
            </FormField>
          </FieldGrid>
        </Card>
        <Card
          title="Personal choices"
          description="For someone's own screen only. Documents, exports and reports always follow the organisation."
        >
          <div className="flex flex-col gap-2.5">
            <Checkbox
              label="People can choose their own language and region"
              {...form.register("allowLocaleOverride")}
            />
            <Checkbox
              label="People can choose their own time zone"
              {...form.register("allowTimeZoneOverride")}
            />
          </div>
        </Card>
      </SettingsForm>
    </>
  );
}
