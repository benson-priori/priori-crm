/**
 * OrganisationProvider — the signed-in session's organisation, applied.
 *
 * Loads GET /me/context once and then:
 *  - configures the display formats (lib/formats) before the pages render,
 *    so every formatCurrency / formatDate follows the organisation;
 *  - paints its colours, tab title, icon, language and the person's display
 *    preferences onto the page (lib/appearance);
 *  - refetches whenever an API response reports a newer settings version
 *    (X-Settings-Version), so a change saved by anyone reaches this tab on
 *    its next request;
 *  - keeps the signed-in user's role in step with their membership.
 *
 * Organisations (ADR-0015):
 *  - every request names the organisation this tab shows (X-Organisation-Id);
 *  - `switchTo` moves the session to another organisation and remounts every
 *    page, so nothing from one organisation outlives the switch;
 *  - a switch made in another tab (sharing the tokens) is followed here, and
 *    a tab the server finds stale (409) reloads into the current one;
 *  - a link naming an organisation (?org=<slug>) switches to it when the
 *    person belongs to it;
 *  - a suspended organisation, or one the person was removed from, is
 *    replaced by a screen offering their other organisations.
 *
 * The last context is remembered per person, so a reload paints the right
 * colours and formats at once instead of flashing the defaults.
 */

import { Building2, LogOut } from "lucide-react";
import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { useAuth } from "@/hooks/auth-context";
import {
  OrganisationContext,
  type OrganisationContextValue,
} from "@/hooks/organisation-context";
import {
  setOrganisationHandlers,
  setRequestOrganisation,
  setSettingsVersionListener,
} from "@/lib/api";
import { applyAppearance } from "@/lib/appearance";
import { configureFormats } from "@/lib/formats";
import {
  readCachedSessionContext,
  writeCachedSessionContext,
} from "@/lib/session-cache";
import { tokenOrganisationId } from "@/lib/auth-storage";
import { listen } from "@/lib/session-channel";
import {
  fetchAppIcon,
  getSessionContext,
  type SessionContext,
} from "@/services/settingsApi";

function appearanceFrom(context: SessionContext | null, iconUrl: string | null) {
  return context
    ? {
        colours: context.colours,
        preferences: context.preferences,
        title: context.organisation.displayName,
        locale: context.screen.locale,
        iconUrl,
      }
    : null;
}

function configureFrom(context: SessionContext | null): void {
  configureFormats(
    context
      ? {
          locale: context.screen.locale,
          timeZone: context.screen.timeZone,
          dateStyle: context.locale.dateStyle,
          currencyDisplay: context.locale.currencyDisplay,
          rowsPerPage: context.preferences.rowsPerPage,
          clock: context.screen.clock ?? "locale",
          firstDayOfWeek: context.screen.firstDayOfWeek ?? "sunday",
        }
      : null
  );
}

export function OrganisationProvider({ children }: { children: ReactNode }) {
  const { user, updateUser, switchOrganisation, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const userId = user?.id ? String(user.id) : undefined;

  const [context, setContextState] = useState<SessionContext | null>(() => {
    // The remembered context is only trusted when it is for the organisation
    // the stored token acts in; after signing in to another organisation it is
    // stale and the first request would be refused (409).
    const remembered = readCachedSessionContext(userId);
    const tokenOrg = tokenOrganisationId();
    const cached =
      remembered && (!tokenOrg || remembered.organisation.id === tokenOrg) ? remembered : null;
    configureFrom(cached);
    // Paint the remembered colours and name before the first frame, so a
    // reload never flashes the defaults while the context is fetched.
    if (cached) applyAppearance(appearanceFrom(cached, null));
    setRequestOrganisation(cached?.organisation.id ?? null);
    return cached;
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [fetchedIconUrl, setIconUrl] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const [linkProblem, setLinkProblem] = useState<string | null>(null);
  const closeNotice = useCallback(() => setNotice(null), []);

  const versionRef = useRef<number | null>(context?.settingsVersion ?? null);
  // Changes only when the organisation itself changes (the switcher), not
  // when the first context arrives, so pages mount once on sign-in.
  const orgRef = useRef<string | null>(context?.organisation.id ?? null);
  const [scopeKey, setScopeKey] = useState(0);
  const inFlight = useRef<Promise<void> | null>(null);

  // Formats are configured before the state update so the render that shows
  // the new context already formats with it.
  const setContext = useCallback((next: SessionContext | null) => {
    configureFrom(next);
    versionRef.current = next?.settingsVersion ?? null;
    const orgId = next?.organisation.id ?? null;
    if (orgId && orgRef.current && orgId !== orgRef.current) {
      setScopeKey((key) => key + 1);
    }
    if (orgId) orgRef.current = orgId;
    setRequestOrganisation(orgId);
    writeCachedSessionContext(next);
    setContextState(next);
  }, []);

  const refresh = useCallback(async () => {
    if (inFlight.current) return inFlight.current;
    inFlight.current = (async () => {
      try {
        const next = await getSessionContext();
        setContext(next);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load your organisation");
      } finally {
        setLoading(false);
        inFlight.current = null;
      }
    })();
    return inFlight.current;
  }, [setContext]);

  /**
   * Reload the context for whatever organisation the tokens are now in (the
   * header is dropped first: the tab's belief is what went stale).
   */
  const followTokens = useCallback(
    async (to = "/") => {
      setRequestOrganisation(null);
      setUnavailable(null);
      // A request that was already in flight carries the old organisation and
      // is about to fail; wait for it, then load the context afresh.
      if (inFlight.current) await inFlight.current;
      await refresh();
      navigate(to, { replace: true });
    },
    [refresh, navigate]
  );

  const switchTo = useCallback(
    async (organisationId: string, to = "/") => {
      await switchOrganisation(organisationId);
      await followTokens(to);
    },
    [switchOrganisation, followTokens]
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Any response reporting a newer settings version triggers one refetch.
  useEffect(() => {
    setSettingsVersionListener((version) => {
      if (versionRef.current !== null && version !== versionRef.current) {
        void refresh();
      }
    });
    return () => setSettingsVersionListener(null);
  }, [refresh]);

  // The server refused this tab's organisation.
  useEffect(() => {
    setOrganisationHandlers({
      onMismatch: () => {
        setNotice("This tab moved to the organisation you switched to in another tab.");
        void followTokens();
      },
      onUnavailable: (message) => setUnavailable(message),
    });
    return () => setOrganisationHandlers(null);
  }, [followTokens]);

  // Another tab that shares these tokens moved to another organisation.
  useEffect(
    () =>
      listen((message) => {
        if (message.type === "organisation-switched") {
          setNotice("You switched organisation in another tab; this tab follows.");
          void followTokens();
        }
      }),
    [followTokens]
  );

  // A link into one organisation (?org=<slug>).
  const linkedSlug = searchParams.get("org");
  const handledLink = useRef<string | null>(null);
  useEffect(() => {
    if (!linkedSlug || !context || handledLink.current === linkedSlug) return;
    handledLink.current = linkedSlug;
    const clear = () =>
      setSearchParams(
        (params) => {
          params.delete("org");
          return params;
        },
        { replace: true }
      );
    if (context.organisation.slug === linkedSlug) {
      clear();
      return;
    }
    const target = context.organisations?.find((o) => o.slug === linkedSlug);
    if (!target) {
      // Unknown address or not a member: the server does not say which.
      setLinkProblem(
        `There is no organisation at "${linkedSlug}" that you belong to. The link may be mistyped, or it may be for an account you are not a member of.`
      );
      clear();
      return;
    }
    void switchTo(target.id, location.pathname)
      .then(() => setNotice(`You are now in ${target.name}.`))
      .catch((err) =>
        setNotice(err instanceof Error ? err.message : "Could not open that organisation.")
      );
  }, [linkedSlug, context, location.pathname, setSearchParams, switchTo]);

  // The role on screen follows the membership (an admin may have changed it).
  const contextRole = context?.user.role;
  useEffect(() => {
    if (contextRole && user && contextRole !== user.role) {
      updateUser({ role: contextRole });
    }
  }, [contextRole, user, updateUser]);

  // App icon: fetched with the bearer token, shown through an object URL.
  const hasIcon = context?.organisation.hasIcon ?? false;
  const iconUrl = hasIcon ? fetchedIconUrl : null;
  const revision = context?.organisation.brandingRevision ?? undefined;
  useEffect(() => {
    if (!hasIcon) return;
    let cancelled = false;
    let objectUrl: string | null = null;
    void fetchAppIcon(revision)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setIconUrl(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setIconUrl(null);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [hasIcon, revision]);

  useEffect(() => {
    applyAppearance(appearanceFrom(context, iconUrl));
  }, [context, iconUrl]);

  // Signing out unmounts the provider: restore the design defaults.
  useEffect(
    () => () => {
      configureFormats(null);
      applyAppearance(null);
      setRequestOrganisation(null);
    },
    []
  );

  const value = useMemo<OrganisationContextValue>(
    () => ({ context, loading, error, iconUrl, refresh, switchTo }),
    [context, loading, error, iconUrl, refresh, switchTo]
  );

  if (linkProblem && context) {
    return (
      <OrganisationContext.Provider value={value}>
        <OrganisationUnavailable
          title="That organisation could not be opened"
          message={linkProblem}
          others={[]}
          onChoose={() => undefined}
          backLabel={`Back to ${context.organisation.displayName}`}
          onBack={() => {
            setLinkProblem(null);
            navigate("/", { replace: true });
          }}
        />
      </OrganisationContext.Provider>
    );
  }

  if (unavailable) {
    const others = (context?.organisations ?? []).filter((o) => !o.current);
    return (
      <OrganisationContext.Provider value={value}>
        <OrganisationUnavailable
          message={unavailable}
          others={others}
          onChoose={(id) => void switchTo(id)}
          onSignOut={() => {
            logout();
            navigate("/login", { replace: true });
          }}
        />
      </OrganisationContext.Provider>
    );
  }

  return (
    <OrganisationContext.Provider value={value}>
      {notice && <Notice message={notice} onClose={closeNotice} />}
      {/* Keyed by organisation: nothing from one organisation outlives a switch. */}
      <Fragment key={scopeKey}>{children}</Fragment>
    </OrganisationContext.Provider>
  );
}

/** A short message about the organisation, at the top of the screen. */
function Notice({ message, onClose }: Readonly<{ message: string; onClose: () => void }>) {
  useEffect(() => {
    const timer = window.setTimeout(onClose, 8000);
    return () => window.clearTimeout(timer);
  }, [message, onClose]);
  return (
    <div
      role="status"
      className="fixed left-1/2 top-4 z-50 flex max-w-lg -translate-x-1/2 items-center gap-3 rounded-2xl border border-gray-200 bg-white px-4 py-3 text-sm text-content-primary shadow-lg"
    >
      <Building2 size={18} className="shrink-0 text-priori-purple" aria-hidden="true" />
      <span>{message}</span>
      <Button
        type="button"
        variant="link"
        onClick={onClose}
        className="ml-2 h-auto shrink-0 p-0 text-xs"
      >
        Dismiss
      </Button>
    </div>
  );
}

/** Shown instead of the app when this organisation cannot be used. */
function OrganisationUnavailable({
  title = "This organisation is not available",
  message,
  others,
  onChoose,
  onSignOut,
  backLabel,
  onBack,
}: Readonly<{
  title?: string;
  message: string;
  others: { id: string; name: string }[];
  onChoose: (id: string) => void;
  onSignOut?: () => void;
  backLabel?: string;
  onBack?: () => void;
}>) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-gray-50 p-6 font-sans">
      <Card padding="lg" className="flex w-full max-w-md flex-col gap-4">
        <h1 className="text-[16px] font-semibold leading-7.5 text-content-primary">
          {title}
        </h1>
        <p className="text-sm text-content-secondary">{message}</p>
        {others.length > 0 && (
          <div className="flex flex-col gap-2">
            <p className="text-sm font-semibold text-content-primary">Open another organisation</p>
            {others.map((organisation) => (
              <Button
                key={organisation.id}
                variant="outline-secondary"
                onClick={() => onChoose(organisation.id)}
                className="justify-start"
              >
                <Building2 size={16} aria-hidden="true" /> {organisation.name}
              </Button>
            ))}
          </div>
        )}
        {onBack && (
          <Button variant="primary" onClick={onBack}>
            <Building2 size={16} aria-hidden="true" /> {backLabel ?? "Go back"}
          </Button>
        )}
        {onSignOut && (
          <Button variant="primary" onClick={onSignOut}>
            <LogOut size={16} aria-hidden="true" /> Sign out
          </Button>
        )}
      </Card>
    </div>
  );
}
