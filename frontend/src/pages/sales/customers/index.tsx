import { ICON } from "@/components/layout/sidebar-styles";
import { Badge } from "@/components/ui/Badge";
import { BulkActionsBar, type BulkAction } from "@/components/ui/BulkActionsBar";
import { Button } from "@/components/ui/Button";
import { Dropdown, type DropdownItem } from "@/components/ui/Dropdown";
import { FilterTabs } from "@/components/ui/FilterTabs";
import { LoadingState } from "@/components/ui/LoadingState";
import { Pagination } from "@/components/ui/Pagination";
import { SearchInput } from "@/components/ui/SearchInput";
import { Table } from "@/components/ui/Table";
import { useConfirm } from "@/hooks/useConfirm";
import {
    bulkResultMessage,
    useTableSelection,
    type BulkActionResult,
} from "@/hooks/useTableSelection";
import { defaultRowsPerPage } from "@/lib/formats";
import { formatCurrency } from "@/lib/utils";
import {
    activateCustomer,
    checkDeleteEligibility,
    deactivateCustomer,
    deleteCustomer,
    getCustomerCounts,
    getCustomers,
    type CustomerSummary,
    type DeleteCheckResult,
    type PaginatedCustomers,
    type StatusCounts,
} from "@/services/customerApi";
import { Ban, CheckCircle, Eye, Pencil, Plus, Trash } from "lucide-react";
import { startTransition, useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

const customerKey = (item: CustomerSummary) => item.id;

/** What a customer owes in each currency, such as "KES 100 + USD 20"; empty if nothing. */
function formatBalances(customer: CustomerSummary) {
    return (customer.balances ?? [])
        .map(({ currency, balance }) => formatCurrency(Number(balance), currency))
        .join(" + ");
}

export default function CustomersPage() {
    const [activeTab, setActiveTab] = useState("all");
    const [search, setSearch] = useState("");
    const [currentPage, setCurrentPage] = useState(1);
    const [perPage, setPerPage] = useState(defaultRowsPerPage);
    const [customers, setCustomers] = useState<CustomerSummary[]>([]);
    const [totalPages, setTotalPages] = useState(1);
    const [counts, setCounts] = useState<StatusCounts>({
        all: 0,
        active: 0,
        inactive: 0,
        deleted: 0,
        owing: 0,
        overdue: 0,
    });
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const { showConfirm, ConfirmDialog } = useConfirm();
    const selection = useTableSelection<CustomerSummary>({
        rows: customers,
        rowKey: customerKey,
    });

    const navigate = useNavigate();

    // Data fetching

    const fetchCustomers = useCallback(async () => {
        setIsLoading(true);
        try {
            const data: PaginatedCustomers = await getCustomers({
                page: currentPage,
                per_page: perPage,
                status: activeTab !== "all" ? activeTab : undefined,
                search: search || undefined,
            });
            setCustomers(data.items);
            setTotalPages(data.total_pages);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed to load customers");
            console.error("Failed to fetch customers:", err);
        } finally {
            setIsLoading(false);
        }
    }, [currentPage, perPage, activeTab, search]);

    const fetchCounts = useCallback(async () => {
        try {
            const data = await getCustomerCounts();
            setCounts(data);
        } catch (err) {
            console.error("Failed to fetch counts:", err);
        }
    }, []);

    const refreshAll = useCallback(() => {
        fetchCustomers();
        fetchCounts();
    }, [fetchCustomers, fetchCounts]);

    useEffect(() => {
        void (async () => { await fetchCustomers(); })();
    }, [fetchCustomers]);
    useEffect(() => {
        void (async () => { await fetchCounts(); })();
    }, [fetchCounts]);

    // Reset to page 1 when filters change
    useEffect(() => {
        startTransition(() => { setCurrentPage(1); });
    }, [activeTab, search]);

    // Actions

    const handleView = (customer: CustomerSummary) => {
        navigate(`/customers/${customer.id}`);
    };

    const handleEdit = (customer: CustomerSummary) => {
        navigate(`/customers/${customer.id}/edit`);
    };

    const handleActivate = (customer: CustomerSummary) => {
        if (customer.status === "active") return;
        showConfirm({
            title: "Activate Customer",
            description: `Are you sure you want to activate ${customer.display_name}?`,
            confirmLabel: "Activate",
            onConfirm: async () => {
                await activateCustomer(customer.id);
                refreshAll();
            }
        });
    };

    const handleDeactivate = (customer: CustomerSummary) => {
        if (customer.status === "inactive") return;

        const owed = formatBalances(customer);
        const hasBalance = owed !== "";

        showConfirm({
            title: "Deactivate Customer",
            description: hasBalance
                ? `${customer.display_name} has an outstanding balance of ${owed}. Are you sure you want to force deactivation?`
                : `Are you sure you want to deactivate ${customer.display_name}?`,
            confirmLabel: hasBalance ? "Force Deactivate" : "Deactivate",
            variant: hasBalance ? "danger" : "default",
            onConfirm: async () => {
                await deactivateCustomer(customer.id, hasBalance);
                refreshAll();
            }
        });
    };

    const handleDelete = async (customer: CustomerSummary) => {
        try {
            const check: DeleteCheckResult = await checkDeleteEligibility(customer.id);

            showConfirm({
                title: check.can_hard_delete ? "Permanently Delete" : "Archive Customer",
                description: check.message,
                confirmLabel: check.can_hard_delete ? "Delete Permanently" : "Archive",
                variant: "danger",
                children: (check.warnings ?? []).length > 0 && (
                    <div className="mt-2 p-3 bg-red-50 border border-red-200 rounded text-red-700 text-sm">
                        <p className="font-semibold mb-1">Warnings:</p>
                        <ul className="list-disc list-inside">
                            {(check.warnings ?? []).map((w, i) => <li key={i}>{w}</li>)}
                        </ul>
                    </div>
                ),
                onConfirm: async () => {
                    await deleteCustomer(customer.id, check.can_hard_delete);
                    refreshAll();
                }
            });
        } catch (err) {
            console.error("Failed to check delete eligibility:", err);
        }
    };

    const handleBulkComplete = (result: BulkActionResult) => {
        refreshAll();
        const message = bulkResultMessage(result, "customer");
        if (message) setError(message);
    };

    const handleBulkActivate = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Activate Customers",
            description: `Are you sure you want to activate ${count} customer${count === 1 ? "" : "s"}?`,
            confirmLabel: "Activate",
            onConfirm: async () => {
                const result = await selection.runBulk((customer) => activateCustomer(customer.id));
                handleBulkComplete(result);
            },
        });
    };

    const handleBulkDeactivate = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Deactivate Customers",
            description: `Are you sure you want to deactivate ${count} customer${count === 1 ? "" : "s"}?`,
            confirmLabel: "Deactivate",
            onConfirm: async () => {
                const result = await selection.runBulk((customer) => deactivateCustomer(customer.id));
                handleBulkComplete(result);
            },
        });
    };

    const handleBulkDelete = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Delete Customers",
            description: `Delete ${count} customer${count === 1 ? "" : "s"}? Any customer with linked records is archived instead of deleted.`,
            confirmLabel: "Delete",
            variant: "danger",
            onConfirm: async () => {
                const result = await selection.runBulk(async (customer) => {
                    const check = await checkDeleteEligibility(customer.id);
                    await deleteCustomer(customer.id, check.can_hard_delete);
                });
                handleBulkComplete(result);
            },
        });
    };

    // Action menu items (contextual per customer status)

    const getActions = (customer: CustomerSummary): DropdownItem[] => {
        const actions: DropdownItem[] = [
            {
                key: "view",
                label: "View",
                icon: <Eye className={ICON} />,
                onClick: () => handleView(customer),
            },
            {
                key: "edit",
                label: "Edit",
                icon: <Pencil className={ICON} />,
                onClick: () => handleEdit(customer),
            },
        ];

        if (customer.status !== "active" && customer.status !== "deleted") {
            actions.push({
                key: "activate",
                label: "Activate",
                icon: <CheckCircle className={ICON} />,
                onClick: () => handleActivate(customer),
            });
        }

        if (customer.status === "active") {
            actions.push({
                key: "deactivate",
                label: "Deactivate",
                icon: <Ban className={ICON} />,
                onClick: () => handleDeactivate(customer),
            });
        }

        if (customer.status !== "deleted") {
            actions.push({
                key: "delete",
                label: "Delete",
                icon: <Trash className={ICON} />,
                danger: true,
                onClick: () => handleDelete(customer),
            });
        }

        return actions;
    };

    // Layout

    const TABS = [
        { key: "all", label: "All", count: counts.all },
        { key: "active", label: "Active", count: counts.active },
        { key: "inactive", label: "Inactive", count: counts.inactive },
    ];

    const columns = [
        {
            key: "name",
            header: "Customer Name",
            render: (item: CustomerSummary) => (
                // Clamped by width, with the full value in the title: a long
                // company name would otherwise widen the table for every row.
                <span
                    className="block max-w-47.5 truncate text-content-primary"
                    title={item.display_name}
                >
                    {item.display_name}
                </span>
            ),
        },
        {
            key: "email",
            header: "Email",
            render: (item: CustomerSummary) => (
                <span
                    className="block max-w-47.5 truncate text-gray-500"
                    title={item.email ?? undefined}
                >
                    {item.email}
                </span>
            ),
        },
        {
            key: "phone",
            header: "Phone",
            render: (item: CustomerSummary) => <span className="text-content-primary">{item.phone}</span>,
        },
        {
            key: "balance",
            header: "Balance",
            render: (item: CustomerSummary) => <span className="text-gray-500">{formatBalances(item) || formatCurrency(0, item.currency)}</span>,
        },
        {
            key: "status",
            header: "Status",
            render: (item: CustomerSummary) => (
                <Badge variant={item.status.toLowerCase() as "active" | "inactive"}>
                    {item.status.charAt(0).toUpperCase() + item.status.slice(1)}
                </Badge>
            ),
        },
        {
            key: "actions",
            header: "Actions",
            className: "w-[120px]",
            render: (item: CustomerSummary) => (
                <Dropdown
                    items={getActions(item)}
                />
            ),
        },
    ];

    const nonInactiveSelected = selection.selectedRows.some((customer) => customer.status !== "inactive");
    const nonActiveSelected = selection.selectedRows.some((customer) => customer.status !== "active");

    const bulkActions: BulkAction[] = [
        {
            key: "activate",
            label: "Activate",
            icon: <CheckCircle className={ICON} />,
            onClick: handleBulkActivate,
            disabled: nonInactiveSelected,
            title: nonInactiveSelected ? "Only inactive customers can be activated" : undefined,
        },
        {
            key: "deactivate",
            label: "Deactivate",
            icon: <Ban className={ICON} />,
            onClick: handleBulkDeactivate,
            disabled: nonActiveSelected,
            title: nonActiveSelected ? "Only active customers can be deactivated" : undefined,
        },
        {
            key: "delete",
            label: "Delete",
            icon: <Trash className={ICON} />,
            variant: "outline-danger",
            onClick: handleBulkDelete,
        },
    ];

    return (
        <div className="flex flex-col space-y-4">
            {error && (
                <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-danger">
                    {error}
                </div>
            )}

            {/* Top Card / Container */}
            <div className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">

                {/* Actions Bar */}
                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <FilterTabs
                        tabs={TABS}
                        activeTab={activeTab}
                        onTabChange={setActiveTab}
                    />

                    <div className="flex items-center gap-4 w-full xl:w-auto">
                        <SearchInput
                            placeholder="Search customer"
                            value={search}
                            onSearchChange={setSearch}
                            className="w-full sm:w-70"
                        />
                        <Button
                            variant="primary"
                            onClick={() => navigate("/customers/add")}>
                            <Plus className={ICON} /> Add Customer
                        </Button>
                    </div>
                </div>

                <BulkActionsBar
                    selectedCount={selection.selectedCount}
                    actions={bulkActions}
                    onClear={selection.clear}
                    isRunning={selection.isRunning}
                    noun="customer"
                />

                {/* Table */}
                <div className="overflow-x-auto rounded-b-lg border border-white">
                    {isLoading ? (
                        <LoadingState message="Loading customers..." />
                    ) : (
                        <Table
                            columns={columns}
                            data={customers}
                            rowKey={customerKey}
                            emptyMessage="No customers found."
                            selection={{
                                selectedKeys: selection.selectedKeys,
                                onChange: selection.setSelectedKeys,
                                rowLabel: (item) => item.display_name,
                            }}
                        />
                    )}
                </div>
            </div>

            {/* Pagination */}
            <div className="py-3 px-4 border border-gray-200 mt-auto bg-white rounded-2xl ">
                <Pagination
                    currentPage={currentPage}
                    totalPages={totalPages}
                    perPage={perPage}
                    onPageChange={setCurrentPage}
                    onPerPageChange={setPerPage}
                />
            </div>

            {/* Confirmation Dialog */}
            {ConfirmDialog}
        </div>
    );
}
