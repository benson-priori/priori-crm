/**
 * The signed-in person's picture as an object URL, or null when they have
 * none. The picture needs the bearer token, so it is fetched as a Blob and
 * refetched when its revision changes.
 */

import { useEffect, useState } from "react";

import { useOrganisation } from "@/hooks/organisation-context";
import { fetchAvatar } from "@/services/settingsApi";

export function useAvatarUrl(): string | null {
  const { context } = useOrganisation();
  const hasAvatar = context?.user.hasAvatar ?? false;
  const revision = context?.user.avatarRevision ?? null;
  const [fetched, setFetched] = useState<string | null>(null);

  useEffect(() => {
    if (!hasAvatar) return;
    let cancelled = false;
    let objectUrl: string | null = null;
    void fetchAvatar(revision)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setFetched(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFetched(null);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [hasAvatar, revision]);

  return hasAvatar ? fetched : null;
}
