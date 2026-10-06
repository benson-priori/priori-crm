/**
 * Audit tab of the platform console: GET /platform/audit, newest first,
 * paginated by the server.
 */

import { LoadingState } from "@/components/ui/LoadingState";
import { Pagination } from "@/components/ui/Pagination";
import { Table } from "@/components/ui/Table";
import { defaultRowsPerPage, formatDateTime } from "@/lib/formats";
import {
  listPlatformAudit,
  type PlatformAuditEntry,
} from "@/services/platformApi";
import { useCallback, useEffect, useState } from "react";
import { ErrorPanel } from "./ErrorPanel";

const entryKey = (item: PlatformAuditEntry) => item.id;

export function AuditPanel() {
  const [entries, setEntries] = useState<PlatformAuditEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const [perPage, setPerPage] = useState(defaultRowsPerPage);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await listPlatformAudit({ page: currentPage, perPage });
      setEntries(data.entries);
      setTotal(data.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit trail");
    } finally {
      setIsLoading(false);
    }
  }, [currentPage, perPage]);

  useEffect(() => {
    void (async () => { await load(); })();
  }, [load]);

  const columns = [
    {
      key: "when",
      header: "When",
      render: (item: PlatformAuditEntry) => (
        <span className="text-gray-500">{formatDateTime(item.createdAt)}</span>
      ),
    },
    {
      key: "action",
      header: "Action",
      render: (item: PlatformAuditEntry) => (
        <span className="text-content-primary">{item.action}</span>
      ),
    },
    {
      key: "entity",
      header: "Entity",
      render: (item: PlatformAuditEntry) => (
        <span className="text-gray-500" title={item.entityId}>
          {item.entityType}
        </span>
      ),
    },
    {
      key: "actor",
      header: "Actor",
      render: (item: PlatformAuditEntry) => (
        <span
          className="block max-w-[220px] truncate text-gray-500"
          title={item.actor?.email}
        >
          {item.actor?.name || item.actor?.email || "System"}
        </span>
      ),
    },
    {
      key: "organisation",
      header: "Organisation",
      render: (item: PlatformAuditEntry) => (
        <span className="block max-w-[220px] truncate text-content-primary">
          {item.organisation?.name ?? "—"}
        </span>
      ),
    },
  ];

  if (error) {
    return (
      <ErrorPanel
        title="The audit trail could not be loaded."
        detail={error}
        onRetry={() => void load()}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4 font-sans">
      <div className="bg-white rounded-2xl border border-gray-200 p-4">
        <div className="overflow-x-auto rounded-b-lg border border-white">
          {isLoading ? (
            <LoadingState message="Loading audit trail..." />
          ) : (
            <Table
              columns={columns}
              data={entries}
              rowKey={entryKey}
              emptyMessage="No audited actions yet."
            />
          )}
        </div>
      </div>

      <div className="py-3 px-4 border border-gray-200 bg-white rounded-2xl">
        <Pagination
          currentPage={currentPage}
          totalPages={Math.max(1, Math.ceil(total / perPage))}
          perPage={perPage}
          onPageChange={setCurrentPage}
          onPerPageChange={(value) => {
            setPerPage(value);
            setCurrentPage(1);
          }}
        />
      </div>
    </div>
  );
}
