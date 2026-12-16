import { useMemo } from "react";

import { SettingsForm } from "@/components/settings/SettingsForm";
import { FieldGrid } from "@/components/ui/Field";
import { FormField } from "@/components/ui/FormField";
import { Input, Textarea } from "@/components/ui/Inputs";
import { Card, PageHeader } from "@/components/ui/Page";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { plural } from "@/lib/formats";
import { securitySchema } from "@/lib/settings/schemas";
import type { SettingsValue } from "@/lib/settings/values";
import { useSettings } from "@/providers/settings-context";

const toForm = (value: SettingsValue<"security">) => ({
  sessionMaxHours: String(value.sessionMaxHours),
  idleTimeoutMinutes: value.idleTimeoutMinutes?.toString() ?? "",
  minPasswordLength: String(value.minPasswordLength),
  invitationDomains: value.invitationDomains.join("\n"),
});

const hours = (count: number) =>
  count % 24 === 0 ? plural(count / 24, "day") : plural(count, "hour");

export default function SecurityPage() {
  // The default is also the longest this server allows.
  const longest =
    useSettings().settings.sections.security.defaults.sessionMaxHours;
  const schema = useMemo(() => securitySchema(longest), [longest]);
  const state = useSettingsForm("security", {
    schema,
    toForm,
    toValue: (values) => values,
  });
  const { form } = state;

  return (
    <>
      <PageHeader
        title="Security"
        description="Sign-in rules for everyone in the organisation"
      />
      <SettingsForm state={state}>
        <Card
          title="Staying signed in"
          description="Counts from the next time someone signs in or opens the app. Nobody is signed out when you save."
        >
          <FieldGrid>
            <FormField
              form={form}
              name="sessionMaxHours"
              label="Sign in again after (hours)"
              hint={`At most ${longest}, which is ${hours(longest)}`}
            >
              {(control) => (
                <Input {...control} inputMode="numeric" className="figures" />
              )}
            </FormField>
            <FormField
              form={form}
              name="idleTimeoutMinutes"
              label="Sign out when not used for (minutes)"
              hint="Empty is never. From 30 minutes to 10080, which is 7 days."
            >
              {(control) => (
                <Input
                  {...control}
                  inputMode="numeric"
                  placeholder="Never"
                  className="figures"
                />
              )}
            </FormField>
          </FieldGrid>
        </Card>
        <Card title="Passwords and invitations">
          <FieldGrid>
            <FormField
              form={form}
              name="minPasswordLength"
              label="Shortest password (characters)"
              hint="From 8 to 64. Counts when someone chooses a new password."
            >
              {(control) => (
                <Input {...control} inputMode="numeric" className="figures" />
              )}
            </FormField>
            <FormField
              form={form}
              name="invitationDomains"
              label="Email domains you can invite"
              hint="One per line, such as example.com. Empty allows any. People already here are not affected."
            >
              {(control) => <Textarea {...control} spellCheck={false} />}
            </FormField>
          </FieldGrid>
        </Card>
      </SettingsForm>
    </>
  );
}
