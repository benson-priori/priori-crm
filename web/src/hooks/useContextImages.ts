import { useObjectUrl } from "@/hooks/useObjectUrl";
import { useResource } from "@/hooks/useResource";
import { useOrganisation } from "@/providers/organisation-context";
import { getAvatar } from "@/services/me";
import { getIcon } from "@/services/settings";

// The sign-in is needed to load them, so they cannot be plain image
// addresses. A new image has a new revision, which is its key.
function useImage(
  kind: string,
  revision: string | null,
  load: (revision: string, signal: AbortSignal) => Promise<{ blob: Blob }>
): string | undefined {
  const image = useResource(
    revision === null ? null : `${kind}?${revision}`,
    (signal) => load(revision ?? "", signal)
  );
  return useObjectUrl(image.data?.blob);
}

/** The organisation's app icon, once it has loaded. */
export function useIconUrl(): string | undefined {
  const { hasIcon, brandingRevision } = useOrganisation().context.organisation;
  return useImage("icon", hasIcon ? (brandingRevision ?? "1") : null, getIcon);
}

/** The signed-in person's picture, once it has loaded. */
export function useAvatarUrl(): string | undefined {
  const { hasAvatar, avatarRevision } = useOrganisation().context.user;
  return useImage("avatar", hasAvatar ? (avatarRevision ?? "1") : null, getAvatar);
}
