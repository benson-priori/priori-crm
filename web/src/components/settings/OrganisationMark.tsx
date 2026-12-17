import { useObjectUrl } from "@/hooks/useObjectUrl";
import { useResource } from "@/hooks/useResource";
import { getOrganisationLogo, type OrganisationDetails } from "@/services/owner";

/** An organisation's logo, or its first letter on its own colour. */
export function OrganisationMark({
  organisation: { id, name, hasLogo, updatedAt, primaryColour },
}: {
  organisation: OrganisationDetails;
}) {
  const version = updatedAt ?? "1";
  const logo = useResource(hasLogo ? `${id}?${version}` : null, (signal) =>
    getOrganisationLogo(id, version, signal)
  );
  const url = useObjectUrl(logo.data?.blob);
  if (url) {
    return (
      <img
        src={url}
        alt=""
        className="size-8.5 shrink-0 rounded-[10px] bg-white object-contain ring-1 ring-line"
      />
    );
  }
  return (
    <span
      aria-hidden
      className="grid size-8.5 shrink-0 place-items-center rounded-[10px] font-heading text-xs font-semibold text-white"
      style={{ background: primaryColour }}
    >
      {name.trim().charAt(0).toUpperCase()}
    </span>
  );
}
