/**
 * Organisations tab of the platform console: the list (client-side search and
 * status tabs, since GET /platform/owners returns every organisation in one
 * response), create / edit, suspend / reactivate, and the module entitlements
 * of the organisation picked with "Manage modules".
 */

import { ICON } from "@/components/layout/sidebar-styles";
import { OrganisationModal } from "@/components/modals/OrganisationModal";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dropdown, type DropdownItem } from "@/components/ui/Dropdown";
import { FilterTabs } from "@/components/ui/FilterTabs";
import { LoadingState } from "@/components/ui/LoadingState";
import { Pagination } from "@/components/ui/Pagination";
import { SearchInput } from "@/components/ui/SearchInput";
import { Table } from "@/components/ui/Table";
import { useConfirm } from "@/hooks/useConfirm";
import { defaultRowsPerPage } from "@/lib/formats";
import { formatDate } from "@/lib/utils";
import {
  listPlatformOwners,
  updatePlatformOwner,
  type PlatformOwnerSummary,
} from "@/services/platformApi";
import { Ban, CheckCircle, Pencil, Plus, ToggleRight } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ErrorPanel } from "./ErrorPanel";
import { ModuleEntitlements } from "./ModuleEntitlements";

const ownerKey = (item: PlatformOwnerSummary) => item.id;

export function OrganisationsPanel() {
  const [owners, setOwners] = useState<PlatformOwnerSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [actionError, setActionError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState("all");
  const [search, setSearch] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const [perPage, setPerPage] = useState(defaultRowsPerPage);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editing, setEditing] = useState<PlatformOwnerSummary | null>(null);
  const [managedId, setManagedId] = useState<string | null>(null);

  const { showConfirm, ConfirmDialog } = useConfirm();

  const load = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const response = await listPlatformOwners();
      setOwners(response.owners);
    } catch (err) {
      setOwners(null);
      setLoadError(
        err instanceof Error ? err.message : "Failed to load organisations"
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void (async () => { await load(); })();
  }, [load]);

  const counts = useMemo(() => {
    const all = owners ?? [];
    return {
      all: all.length,
      active: all.filter((o) => o.status === "active").length,
      suspended: all.filter((o) => o.status === "suspended").length,
    };
  }, [owners]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return (owners ?? []).filter(
      (o) =>
        (activeTab === "all" || o.status === activeTab) &&
        (!needle ||
          o.fullName.toLowerCase().includes(needle) ||
          o.slug.toLowerCase().includes(needle))
    );
  }, [owners, activeTab, search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / perPage));
  const page = Math.min(currentPage, totalPages);
  const rows = filtered.slice((page - 1) * perPage, page * perPage);

  const managed = owners?.find((o) => o.id === managedId) ?? null;

  const openCreate = () => {
    setEditing(null);
    setIsModalOpen(true);
  };

  const openEdit = (owner: PlatformOwnerSummary) => {
    setEditing(owner);
    setIsModalOpen(true);
  };

  const handleSuspend = (owner: PlatformOwnerSummary) => {
    showConfirm({
      title: "Suspend organisation?",
      description: `Suspend ${owner.fullName}? Its ${owner.members} member${owner.members === 1 ? "" : "s"} can no longer use it: their requests are refused until you reactivate it. No data is deleted. The change is audited.`,
      confirmLabel: "Yes, suspend",
      variant: "danger",
      onConfirm: async () => {
        try {
          await updatePlatformOwner(owner.id, { status: "suspended" });
          setActionError(null);
          await load();
        } catch (err) {
          setActionError(
            err instanceof Error ? err.message : "Failed to suspend organisation"
          );
        }
      },
    });
  };

  const handleReactivate = (owner: PlatformOwnerSummary) => {
    showConfirm({
      title: "Reactivate organisation?",
      description: `Reactivate ${owner.fullName}? Its members can use it again straight away.`,
      confirmLabel: "Yes, reactivate",
      onConfirm: async () => {
        try {
          await updatePlatformOwner(owner.id, { status: "active" });
          setActionError(null);
          await load();
        } catch (err) {
          setActionError(
            err instanceof Error
              ? err.message
              : "Failed to reactivate organisation"
          );
        }
      },
    });
  };

  const getActions = (owner: PlatformOwnerSummary): DropdownItem[] => {
    const actions: DropdownItem[] = [
      {
        key: "edit",
        label: "Edit",
        icon: <Pencil className={ICON} />,
        onClick: () => openEdit(owner),
      },
      {
        key: "modules",
        label: "Manage modules",
        icon: <ToggleRight className={ICON} />,
        onClick: () => setManagedId(owner.id),
      },
    ];
    if (owner.status === "suspended") {
      actions.push({
        key: "reactivate",
        label: "Reactivate",
        icon: <CheckCircle className={ICON} />,
        onClick: () => handleReactivate(owner),
      });
    } else {
      actions.push({
        key: "suspend",
        label: "Suspend",
        icon: <Ban className={ICON} />,
        danger: true,
        onClick: () => handleSuspend(owner),
      });
    }
    return actions;
  };

  const TABS = [
    { key: "all", label: "All", count: counts.all },
    { key: "active", label: "Active", count: counts.active },
    { key: "suspended", label: "Suspended", count: counts.suspended },
  ];

  const columns = [
    {
      key: "name",
      header: "Organisation",
      render: (item: PlatformOwnerSummary) => (
        <span
          className="block max-w-[240px] truncate text-content-primary"
          title={item.fullName}
        >
          {item.fullName}
        </span>
      ),
    },
    {
      key: "slug",
      header: "Slug",
      render: (item: PlatformOwnerSummary) => (
        <span className="text-gray-500">{item.slug}</span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (item: PlatformOwnerSummary) => (
        <Badge variant={item.status === "active" ? "active" : "inactive"}>
          {item.status === "active" ? "Active" : "Suspended"}
        </Badge>
      ),
    },
    {
      key: "members",
      header: "Members",
      render: (item: PlatformOwnerSummary) => (
        <span className="text-content-primary">{item.members}</span>
      ),
    },
    {
      key: "created",
      header: "Created",
      render: (item: PlatformOwnerSummary) => (
        <span className="text-gray-500">
          {item.createdAt ? formatDate(item.createdAt, "table") : "—"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      className: "w-[120px]",
      render: (item: PlatformOwnerSummary) => (
        <Dropdown items={getActions(item)} />
      ),
    },
  ];

  if (loadError) {
    return (
      <ErrorPanel
        title="The platform API could not be reached."
        detail={`Organisations could not be loaded. (${loadError})`}
        onRetry={() => void load()}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4 font-sans">
      {actionError && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-red-700">
          {actionError}
        </div>
      )}

      <div className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">
        <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
          <FilterTabs
            tabs={TABS}
            activeTab={activeTab}
            onTabChange={(key) => {
              setActiveTab(key);
              setCurrentPage(1);
            }}
          />

          <div className="flex items-center gap-4 w-full xl:w-auto">
            <SearchInput
              placeholder="Search name or slug"
              value={search}
              onSearchChange={(value) => {
                setSearch(value);
                setCurrentPage(1);
              }}
              className="w-full sm:w-70"
            />
            <Button variant="primary" className="h-control" onClick={openCreate}>
              <Plus className={ICON} /> Add Organisation
            </Button>
          </div>
        </div>

        <div className="overflow-x-auto rounded-b-lg border border-white">
          {isLoading && owners === null ? (
            <LoadingState message="Loading organisations..." />
          ) : (
            <Table
              columns={columns}
              data={rows}
              rowKey={ownerKey}
              emptyMessage={
                owners?.length === 0
                  ? "No organisations yet. Add the first one to get started."
                  : "No organisations match."
              }
            />
          )}
        </div>
      </div>

      <div className="py-3 px-4 border border-gray-200 bg-white rounded-2xl">
        <Pagination
          currentPage={page}
          totalPages={totalPages}
          perPage={perPage}
          onPageChange={setCurrentPage}
          onPerPageChange={(value) => {
            setPerPage(value);
            setCurrentPage(1);
          }}
        />
      </div>

      {managed && <ModuleEntitlements key={managed.id} owner={managed} />}

      {ConfirmDialog}

      <OrganisationModal
        isOpen={isModalOpen}
        onClose={() => {
          setIsModalOpen(false);
          setEditing(null);
        }}
        organisation={editing}
        onSaved={() => void load()}
      />
    </div>
  );
}
