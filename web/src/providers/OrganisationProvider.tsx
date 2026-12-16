import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { FullPage, FullPageLoading } from "@/components/layout/FullPage";
import { Button } from "@/components/ui/Button";
import { ErrorState, FormError } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { watchResponses } from "@/lib/api";
import { applyAppearance } from "@/lib/appearance";
import { errorMessage, isCancelled } from "@/lib/errors";
import { setFormats } from "@/lib/formats";
import { linkedOrganisation } from "@/lib/redirects";
import { hasRole, toRole } from "@/lib/roles";
import { signOut } from "@/lib/session";
import { useAuth } from "@/providers/auth-context";
import { useToast } from "@/providers/feedback-context";
import {
  OrganisationContext,
  type OrganisationContextValue,
} from "@/providers/organisation-context";
import { getSessionContext, type SessionContext } from "@/services/context";

async function loadContext(signal: AbortSignal): Promise<SessionContext> {
  const context = await getSessionContext(signal);
  // Before the answer is rendered, so the first amounts are already right.
  if (!signal.aborted) setFormats({ ...context.screen, ...context.locale });
  return context;
}

/**
 * The organisation this tab shows, for everything inside it.
 *
 * RequireAuth gives it a key for each person and organisation, so moving
 * removes every page with all it had loaded, and cancels its requests.
 */
export function OrganisationProvider({ children }: { children: ReactNode }) {
  const { data: context, error, reload } = useResource("context", loadContext);
  const [unavailable, setUnavailable] = useState<string | null>(null);

  // A save by anyone reaches this tab with its next request.
  const version = useRef<number | undefined>(undefined);
  useEffect(() => {
    version.current = context?.settingsVersion;
    applyAppearance(context ?? null);
  }, [context]);
  useEffect(
    () =>
      watchResponses({
        onSettingsVersion: (latest) => {
          if (version.current === undefined || version.current === latest) return;
          version.current = latest;
          reload();
        },
        onOrganisationUnavailable: setUnavailable,
      }),
    [reload]
  );
  useEffect(
    () => () => {
      setFormats(null);
      applyAppearance(null);
    },
    []
  );

  const value = useMemo<OrganisationContextValue | null>(() => {
    if (!context) return null;
    const role = toRole(context.user.role);
    return {
      context,
      role,
      can: ({ modules = [], role: least = "member" }) =>
        hasRole(role, least) &&
        modules.every((module) => context.enabledModules[module] !== false),
      reload,
    };
  }, [context, reload]);

  if (unavailable) {
    return <Unavailable message={unavailable} context={context} />;
  }
  if (value) {
    return (
      <OrganisationContext value={value}>
        <LinkedOrganisation context={value.context}>
          {children}
        </LinkedOrganisation>
      </OrganisationContext>
    );
  }
  if (error) {
    return (
      <FullPage>
        <ErrorState
          title="Your organisation could not be opened"
          message={errorMessage(error)}
          onRetry={reload}
        />
        <Button variant="ghost" onClick={signOut}>
          Sign out
        </Button>
      </FullPage>
    );
  }
  return <FullPageLoading />;
}

/** Follow a link into one organisation (`?org=acme`), then drop it from the address. */
function LinkedOrganisation({
  context,
  children,
}: {
  context: SessionContext;
  children: ReactNode;
}) {
  const { switchTo } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const slug = linkedOrganisation(search)?.toLowerCase();
  const target = context.organisations.find((item) => item.slug === slug)?.id;
  const moving = target !== undefined && target !== context.organisation.id;

  useEffect(() => {
    if (!slug) return;
    const params = new URLSearchParams(search);
    params.delete("org");
    const rest = params.toString();
    const path = `${pathname}${rest ? `?${rest}` : ""}`;
    if (moving) {
      switchTo(target, path).catch((error: unknown) => {
        if (isCancelled(error)) return;
        void navigate(path, { replace: true });
        toast.error(errorMessage(error));
      });
      return;
    }
    if (!target) {
      // Does not say whether it exists: the API would not either.
      toast.error("That link is for an organisation you are not a member of.");
    }
    void navigate(path, { replace: true });
  }, [slug, search, pathname, target, moving, switchTo, navigate, toast]);

  // No page opens on an address that is about to change.
  return slug ? <FullPageLoading /> : children;
}

/** The organisation was suspended, or the person was removed from it. */
function Unavailable({
  message,
  context,
}: {
  message: string;
  context: SessionContext | undefined;
}) {
  const { switchTo } = useAuth();
  const [error, setError] = useState<string>();
  const others = (context?.organisations ?? []).filter(
    (item) => item.id !== context?.organisation.id
  );
  return (
    <FullPage>
      <ErrorState title="This organisation is not available" message={message} />
      <FormError message={error} />
      {others.map((item) => (
        <Button
          key={item.id}
          onClick={() => {
            switchTo(item.id).catch((reason: unknown) =>
              setError(errorMessage(reason))
            );
          }}
        >
          Open {item.name}
        </Button>
      ))}
      <Button variant="ghost" onClick={signOut}>
        Sign out
      </Button>
    </FullPage>
  );
}
