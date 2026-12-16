import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { HOME } from "@/lib/sections";
import { followOtherTabs, startSession } from "@/lib/session";
import {
  AuthContext,
  type AuthContextValue,
  type PendingChoice,
} from "@/providers/auth-context";
import { switchOrganisation } from "@/services/auth";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [choice, setChoice] = useState<PendingChoice | null>(null);
  const [move, setMove] = useState<{ organisationId: string; path: string }>();

  useEffect(() => {
    const stop = followOtherTabs();
    void startSession();
    return stop;
  }, []);

  const switchTo = useCallback(async (organisationId: string, path = HOME) => {
    setMove({ organisationId, path });
    await switchOrganisation(organisationId);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      choice,
      setChoice,
      switchTo,
      // Any other move came from another tab, so this one starts at home.
      pathAfterMove: (organisationId) =>
        move?.organisationId === organisationId ? move.path : HOME,
    }),
    [choice, switchTo, move]
  );
  return <AuthContext value={value}>{children}</AuthContext>;
}
