import { ArrowLeftRight, IdCard, Palette, Trash2 } from "lucide-react";

import { OrganisationMark } from "@/components/settings/OrganisationMark";
import { Avatar } from "@/components/ui/Avatar";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ActionMenu } from "@/components/ui/Menu";
import { useSwitchOrganisation } from "@/hooks/useSwitchOrganisation";
import { ROLE_LABELS, toRole } from "@/lib/roles";
import { SETTINGS_PAGES } from "@/lib/settings/pages";
import { useOrganisation } from "@/providers/organisation-context";
import type { OrganisationDetails } from "@/services/owner";

interface Row {
  id: string;
  name: string;
  role: string;
  /** Only for the organisations the person is an admin of. */
  details: OrganisationDetails | undefined;
}

const NONE = <span className="text-muted">—</span>;

export function OrganisationsTable({
  administered,
  onRemove,
}: {
  administered: readonly OrganisationDetails[];
  onRemove: (organisation: { id: string; name: string }) => void;
}) {
  const { context } = useOrganisation();
  const { move, switching } = useSwitchOrganisation();
  const here = context.organisation.id;

  // The people in an organisation with a lower role see only its name.
  const rows: Row[] = [
    ...administered.map((item) => ({
      id: item.id,
      name: item.name,
      role: item.role,
      details: item,
    })),
    ...context.organisations
      .filter(({ id }) => !administered.some((item) => item.id === id))
      .map(({ id, name, role }) => ({ id, name, role, details: undefined })),
  ];

  const columns: Column<Row>[] = [
    {
      key: "name",
      header: "Organisation",
      cell: ({ name, role, details }) => (
        <span className="flex min-w-0 items-center gap-2.5">
          {details ? (
            <OrganisationMark organisation={details} />
          ) : (
            <Avatar square name={name} />
          )}
          <span className="min-w-0">
            <span className="block break-words">{name}</span>
            <span className="block text-xs font-normal break-words text-muted">
              {details
                ? [details.address, details.city].filter(Boolean).join(", ") ||
                  "No address"
                : `You are a ${ROLE_LABELS[toRole(role)].toLowerCase()} here`}
            </span>
          </span>
        </span>
      ),
    },
    {
      key: "contact",
      header: "Contact",
      cell: ({ details }) =>
        details?.email || details?.phone ? (
          <span className="min-w-0 max-md:text-end">
            <span className="block max-md:wrap-anywhere">{details.email}</span>
            <span className="block text-xs text-muted">{details.phone}</span>
          </span>
        ) : (
          NONE
        ),
    },
    {
      key: "pin",
      header: "KRA PIN",
      cell: ({ details }) => details?.taxPin ?? NONE,
    },
    {
      key: "branding",
      header: "Branding",
      cell: ({ details }) =>
        details ? (
          <span className="flex items-center gap-2 whitespace-nowrap">
            <Swatches colours={[details.primaryColour, details.accentColour]} />
            <span className="text-xs text-muted">
              {details.hasLogo ? "Logo" : "No logo"}
            </span>
          </span>
        ) : (
          NONE
        ),
    },
    {
      key: "status",
      header: "Status",
      cell: ({ id, name }) =>
        id === here ? (
          <Badge tone="ok">You are here</Badge>
        ) : (
          <Button
            size="sm"
            disabled={switching}
            aria-label={`Switch to ${name}`}
            onClick={() => void move(id)}
          >
            Switch
          </Button>
        ),
    },
  ];

  return (
    <DataTable
      label="Organisations"
      columns={columns}
      rows={rows}
      rowKey={({ id }) => id}
      actions={({ id, name, details }) => {
        const edit = (path: string) =>
          id === here ? { to: path } : { onSelect: () => void move(id, path) };
        return (
          <ActionMenu
            label={`Actions for ${name}`}
            items={[
              id !== here && {
                label: "Switch to this organisation",
                icon: ArrowLeftRight,
                onSelect: () => void move(id),
              },
              details && {
                label: "Edit details",
                icon: IdCard,
                ...edit(SETTINGS_PAGES.company.path),
              },
              details && {
                label: "Edit branding",
                icon: Palette,
                ...edit(SETTINGS_PAGES.branding.path),
              },
              details && id !== here && { separator: true },
              details &&
                id !== here && {
                  label: "Remove organisation",
                  icon: Trash2,
                  danger: true,
                  onSelect: () => onRemove({ id, name }),
                },
            ]}
          />
        );
      }}
    />
  );
}

function Swatches({ colours }: { colours: readonly string[] }) {
  return (
    <span aria-hidden className="inline-flex gap-0.5 rounded-md border border-line p-0.5">
      {colours.map((colour, index) => (
        <span
          key={index}
          className="h-4 w-3 rounded-[3px]"
          style={{ background: colour }}
        />
      ))}
    </span>
  );
}
