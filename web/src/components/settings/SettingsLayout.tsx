import { useCallback, useEffect, useMemo, useRef, type ReactNode } from "react";
import { Outlet } from "react-router-dom";

import { SettingsNav } from "@/components/settings/SettingsNav";
import { ResourceView } from "@/components/ui/States";
import { useResource, type Resource } from "@/hooks/useResource";
import { useOrganisation } from "@/providers/organisation-context";
import {
  SettingsContext,
  type SettingsContextValue,
} from "@/providers/settings-context";
import { getSettings, type OrganisationSettings } from "@/services/settings";

/** The list of settings beside each page, and the settings they all share. */
export default function SettingsLayout() {
  const settings = useResource("settings", getSettings);

  // Saved by a colleague or in another tab: forms without changes follow.
  const { context } = useOrganisation();
  const version = useRef(context.settingsVersion);
  const { reload } = settings;
  useEffect(() => {
    if (version.current === context.settingsVersion) return;
    version.current = context.settingsVersion;
    reload();
  }, [context.settingsVersion, reload]);

  return (
    <div className="grid gap-x-7 gap-y-4 lg:grid-cols-[200px_minmax(0,1fr)]">
      <SettingsNav />
      <div className="min-w-0">
        <ResourceView resource={settings}>
          {(data) => (
            <SharedSettings data={data} resource={settings}>
              <Outlet />
            </SharedSettings>
          )}
        </ResourceView>
      </div>
    </div>
  );
}

function SharedSettings({
  data,
  resource,
  children,
}: {
  data: OrganisationSettings;
  resource: Resource<OrganisationSettings>;
  children: ReactNode;
}) {
  const { reload: reloadContext } = useOrganisation();
  const { setData, reload } = resource;

  // Two sections saved one after the other: the second builds on the first.
  const latest = useRef(data);
  useEffect(() => {
    latest.current = data;
  }, [data]);

  const onSaved = useCallback<SettingsContextValue["onSaved"]>(
    (section) => {
      latest.current = {
        ...latest.current,
        sections: { ...latest.current.sections, [section.key]: section },
      };
      setData(latest.current);
      reloadContext();
    },
    [setData, reloadContext]
  );
  const refresh = useCallback(() => {
    reload();
    reloadContext();
  }, [reload, reloadContext]);

  const value = useMemo(
    () => ({ settings: data, onSaved, refresh }),
    [data, onSaved, refresh]
  );
  return <SettingsContext value={value}>{children}</SettingsContext>;
}
