/**
 * Module entitlements for one organisation (ADR-0011).
 *
 * Behaviour rules (from the issue's consolidation review):
 * - PESSIMISTIC updates: the toggle state is never flipped locally — the
 *   PATCH resolves, then the whole table is refetched, so the screen always
 *   shows the server's resolved state.
 * - Revoking a module is destructive to tenant workflows, so a confirmation
 *   dialog names the organisation AND the module before any disable PATCH.
 * - Essential modules render locked with the backend's 422 rationale as a
 *   hint — the API refuses to disable them.
 * - Error states always render explanatory copy with a retry action.
 */

import { Lock } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { LoadingState } from "@/components/ui/LoadingState";
import { Toggle } from "@/components/ui/Toggle";
import { moduleLabel } from "@/lib/module-labels";
import {
  getOwnerModuleSettings,
  setOwnerModuleEnabled,
  type ModuleSettingState,
  type PlatformOwnerSummary,
} from "@/services/platformApi";
import { ErrorPanel } from "./ErrorPanel";

const ESSENTIAL_HINT =
  "Essential module (auth, organisation profile, health, dashboard) — always enabled; the platform API refuses to disable it (422).";

export function ModuleEntitlements({
  owner,
}: Readonly<{ owner: PlatformOwnerSummary }>) {
  const ownerId = owner.id;
  const [modules, setModules] = useState<ModuleSettingState[] | null>(null);
  const [modulesError, setModulesError] = useState<string | null>(null);
  const [modulesLoading, setModulesLoading] = useState(false);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingRevoke, setPendingRevoke] = useState<ModuleSettingState | null>(
    null
  );

  const loadModules = useCallback(async () => {
    setModulesLoading(true);
    setModulesError(null);
    try {
      const response = await getOwnerModuleSettings(ownerId);
      setModules(response.modules);
    } catch (err) {
      setModules(null);
      setModulesError(
        err instanceof Error ? err.message : "Failed to load module entitlements"
      );
    } finally {
      setModulesLoading(false);
    }
  }, [ownerId]);

  useEffect(() => {
    void (async () => { await loadModules(); })();
  }, [loadModules]);

  /** PATCH, then refetch the whole table (also on failure). */
  const applyChange = useCallback(
    async (module: ModuleSettingState, enabled: boolean) => {
      setSavingKey(module.moduleKey);
      setActionError(null);
      try {
        await setOwnerModuleEnabled(ownerId, module.moduleKey, enabled);
      } catch (err) {
        setActionError(
          err instanceof Error
            ? `${enabled ? "Granting" : "Revoking"} “${moduleLabel(module.moduleKey)}” failed: ${err.message}`
            : "The change could not be applied."
        );
      } finally {
        setSavingKey(null);
        await loadModules();
      }
    },
    [ownerId, loadModules]
  );

  const handleToggle = (module: ModuleSettingState, next: boolean) => {
    if (!next) {
      setPendingRevoke(module);
      return;
    }
    void applyChange(module, true);
  };

  const confirmRevoke = () => {
    if (!pendingRevoke) return;
    const module = pendingRevoke;
    setPendingRevoke(null);
    void applyChange(module, false);
  };

  const toggleable = modules?.filter((m) => !m.essential) ?? [];
  const essential = modules?.filter((m) => m.essential) ?? [];

  return (
    <section className="flex flex-col gap-3">
      <div>
        <h2 className="text-lg font-semibold text-gray-900">
          Module entitlements — {owner.fullName}
        </h2>
        <p className="text-sm text-gray-500">
          The state shown is the server&apos;s resolved state (a module with no
          explicit override is enabled by default). Disabling a module blocks
          its pages and APIs for every user in the organisation. Grants and
          revocations are audited with you as the actor.
        </p>
      </div>

      {actionError && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {actionError}
        </p>
      )}

      {modulesLoading && modules === null && (
        <LoadingState message="Loading module entitlements..." />
      )}

      {modulesError && (
        <ErrorPanel
          title="Module entitlements could not be loaded."
          detail={`The entitlement table for ${owner.fullName} did not load — no change has been made. (${modulesError})`}
          onRetry={() => void loadModules()}
        />
      )}

      {modules !== null && !modulesError && (
        <>
          <ul className="divide-y divide-gray-200 rounded-xl border border-gray-200 bg-white">
            {toggleable.map((module) => (
              <li
                key={module.moduleKey}
                className="flex items-center justify-between gap-4 px-4 py-3"
              >
                <div className="min-w-0">
                  <span className="text-sm font-medium text-gray-800">
                    {moduleLabel(module.moduleKey)}
                  </span>
                  <p className="text-xs text-gray-400">
                    {module.enabled ? "Granted" : "Revoked"}
                  </p>
                </div>
                <Toggle
                  checked={module.enabled}
                  disabled={savingKey !== null || modulesLoading}
                  aria-label={`${module.enabled ? "Revoke" : "Grant"} ${moduleLabel(module.moduleKey)} for ${owner.fullName}`}
                  onChange={(next) => handleToggle(module, next)}
                />
              </li>
            ))}
          </ul>

          <div className="mt-2">
            <h3 className="text-sm font-semibold text-gray-900">
              Essential modules
            </h3>
            <p className="text-xs text-gray-500">
              Core infrastructure — always enabled and never revocable.
            </p>
          </div>
          <ul className="divide-y divide-gray-200 rounded-xl border border-gray-200 bg-white">
            {essential.map((module) => (
              <li
                key={module.moduleKey}
                className="flex items-center justify-between gap-4 px-4 py-3"
              >
                <span className="text-sm font-medium text-gray-800">
                  {moduleLabel(module.moduleKey)}
                </span>
                <span
                  className="flex items-center gap-1.5 text-xs font-medium text-gray-400"
                  title={ESSENTIAL_HINT}
                >
                  <Lock size={14} aria-hidden="true" />
                  Always on
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      <Dialog
        isOpen={pendingRevoke !== null}
        onClose={() => setPendingRevoke(null)}
        title="Revoke module?"
        variant="danger"
        confirmLabel="Revoke module"
        cancelLabel="Keep enabled"
        onConfirm={confirmRevoke}
        description={
          pendingRevoke
            ? `Revoke “${moduleLabel(pendingRevoke.moduleKey)}” for ${owner.fullName}? Every user in the organisation immediately loses access to its pages and APIs. The change is audited and can be granted again at any time.`
            : undefined
        }
      />
    </section>
  );
}
