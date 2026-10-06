import { ICON } from "@/components/layout/sidebar-styles";
import { RecordPaymentModal } from "@/components/modals/RecordPaymentModal";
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
import { formatCurrency, formatDate, saveBlob } from "@/lib/utils";
import {
    deleteInvoice,
    downloadInvoicePdf,
    getInvoiceCounts,
    getInvoices,
    markAsSent,
    sendInvoice,
    type InvoiceStatusCounts,
    type InvoiceSummary
} from "@/services/invoiceApi";
import { CheckCircle, CreditCard, Download, Eye, Pencil, Plus, Send, Trash } from "lucide-react";
import { startTransition, useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { defaultRowsPerPage } from "@/lib/formats";

const invoiceKey = (item: InvoiceSummary) => item.id;

const invoiceKey = (item: InvoiceSummary) => item.id;

export default function InvoicesPage() {
    const [activeTab, setActiveTab] = useState("all");
    const [search, setSearch] = useState("");
    const [currentPage, setCurrentPage] = useState(1);
    const [perPage, setPerPage] = useState(defaultRowsPerPage);
    const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
    const [totalPages, setTotalPages] = useState(1);
    const [counts, setCounts] = useState<InvoiceStatusCounts>({
        all: 0, draft: 0, sent: 0, partial: 0, paid: 0, overdue: 0, canceled: 0,
    });
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [paymentTarget, setPaymentTarget] = useState<InvoiceSummary | null>(null);
    // const [isExporting, setIsExporting] = useState(false);
    const { showConfirm, ConfirmDialog } = useConfirm();
    const selection = useTableSelection<InvoiceSummary>({
        rows: invoices,
        rowKey: invoiceKey,
    });

    const navigate = useNavigate();

    const fetchInvoices = useCallback(async () => {
        setIsLoading(true);
        try {
            // One tab per stored status, so each tab's filter is its own
            // status and its count (TABS below) matches the rows returned.
            const statusMap: Record<string, string | undefined> = {
                all: undefined,
                draft: "draft",
                sent: "sent",
                partial: "partial",
                paid: "paid",
                overdue: "overdue",
                canceled: "canceled",
            };
            const data = await getInvoices({
                page: currentPage,
                per_page: perPage,
                status: statusMap[activeTab],
                search: search || undefined,
            });
            setInvoices(data.items);
            setTotalPages(data.total_pages);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed to load expenses");
            console.error("[InvoicesPage] Failed to fetch invoices:", err);
        } finally {
            setIsLoading(false);
        }
    }, [currentPage, perPage, activeTab, search]);

    const fetchCounts = useCallback(async () => {
        try {
            const data = await getInvoiceCounts();
            setCounts(data);
        } catch (err) {
            console.error("[InvoicesPage] Failed to fetch counts:", err);
            setError(err instanceof Error ? err.message : "Failed to fetch counts");
        }
    }, []);

    useEffect(() => {
        void (async () => { await fetchInvoices(); })();
    }, [fetchInvoices]);

    useEffect(() => {
        void (async () => { await fetchCounts(); })();
    }, [fetchCounts]);

    useEffect(() => {
        startTransition(() => { setCurrentPage(1); });
    }, [activeTab, search]);


    const handleSend = (invoice: InvoiceSummary) => {
        showConfirm({
            title: "Send invoice?",
            description: `Send ${invoice.invoice_number} to the customer by email? It will be marked as Sent.`,
            confirmLabel: "Yes, send",
            onConfirm: async () => {
                try {
                    await sendInvoice(invoice.id);
                    fetchInvoices();
                    fetchCounts();
                } catch (err) {
                    setError(err instanceof Error ? err.message : "Failed to send invoice");
                }
            },
        });
    };

    const handleMarkAsSent = (invoice: InvoiceSummary) => {
        showConfirm({
            title: "Mark as sent?",
            description: "Are you sure you want to mark this invoice as sent?",
            confirmLabel: "Yes, mark as sent",
            onConfirm: async () => {
                try {
                    await markAsSent(invoice.id);
                    fetchInvoices();
                    fetchCounts();
                } catch (err) {
                    setError(err instanceof Error ? err.message : "Failed to mark invoice as sent");
                }
            },
        });
    };

    const handleDelete = (invoice: InvoiceSummary) => {
        showConfirm({
            title: "Delete invoice?",
            description: "Are you sure you want to delete this invoice? This action cannot be undone.",
            confirmLabel: "Yes, delete it",
            variant: "danger",
            onConfirm: async () => {
                try {
                    await deleteInvoice(invoice.id);
                    fetchInvoices();
                    fetchCounts();
                } catch (err) {
                    setError(err instanceof Error ? err.message : "Failed to delete invoice");
                }
            },
        });
    };

    const handleDownload = async (invoice: InvoiceSummary) => {
        try {
            const blob = await downloadInvoicePdf(invoice.id);
            saveBlob(blob, `Invoice_${invoice.invoice_number}.pdf`);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed to download PDF");
        }
    };

    const handleBulkComplete = (result: BulkActionResult) => {
        fetchInvoices();
        fetchCounts();
        const message = bulkResultMessage(result, "invoice");
        if (message) setError(message);
    };

    const handleBulkDelete = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Delete invoices?",
            description: `Are you sure you want to delete ${count} invoice${count === 1 ? "" : "s"}? This action cannot be undone.`,
            confirmLabel: "Yes, delete them",
            variant: "danger",
            onConfirm: async () => {
                const result = await selection.runBulk((invoice) => deleteInvoice(invoice.id));
                handleBulkComplete(result);
            },
        });
    };

    const handleBulkMarkAsSent = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Mark as sent?",
            description: `Are you sure you want to mark ${count} invoice${count === 1 ? "" : "s"} as sent?`,
            confirmLabel: "Yes, mark as sent",
            onConfirm: async () => {
                const result = await selection.runBulk((invoice) => markAsSent(invoice.id));
                handleBulkComplete(result);
            },
        });
    };

    const handleBulkDownload = async () => {
        const result = await selection.runBulk((invoice) => handleDownload(invoice));
        if (result.failed > 0) {
            setError(
                `${result.succeeded} invoice${result.succeeded === 1 ? "" : "s"} downloaded, ${result.failed} failed.`
            );
        }
    };

    // const handleExport = async () => {
    //     const statusMap: Record<string, string | undefined> = {
    //         all: undefined,
    //         pending: "draft",
    //         paid: "paid",
    //         overdue: "overdue",
    //     };

    //     setIsExporting(true);
    //     try {
    //         const blob = await exportInvoicesExcel({
    //             status: statusMap[activeTab],
    //         });
    //         saveBlob(blob, `Invoices_${new Date().toISOString().split("T")[0]}.xlsx`);
    //     } catch (err) {
    //         setError(err instanceof Error ? err.message : "Failed to export invoices");
    //     } finally {
    //         setIsExporting(false);
    //     }
    // };

    const getActions = (invoice: InvoiceSummary): DropdownItem[] => {
        const actions: DropdownItem[] = [
            {
                key: "view",
                label: "View",
                icon: <Eye className={ICON} />,
                onClick: () => navigate(`/invoices/${invoice.id}`),
            },
            {
                key: "download",
                label: "Download",
                icon: <Download className={ICON} />,
                onClick: () => void handleDownload(invoice),
            },
        ];

        // Draft-only actions
        if (invoice.status === "draft") {
            actions.push({
                key: "edit",
                label: "Edit",
                icon: <Pencil className={ICON} />,
                onClick: () => navigate(`/invoices/${invoice.id}/edit`),
            });
        }

        // Send actions (draft only)
        if (invoice.status === "draft") {
            actions.push({
                key: "send",
                label: "Send",
                icon: <Send className={ICON} />,
                onClick: () => handleSend(invoice),
            });
            actions.push({
                key: "mark-as-sent",
                label: "Mark as sent",
                icon: <CheckCircle className={ICON} />,
                onClick: () => handleMarkAsSent(invoice),
            });
        }

        // Record payment: SENT/PARTIAL/OVERDUE only, while there is still a balance
        if ((invoice.status === "sent" || invoice.status === "partial" || invoice.status === "overdue") && Number(invoice.balance_due) > 0) {
            actions.push({
                key: "record-payment",
                label: "Record payment",
                icon: <CreditCard className={ICON} />,
                onClick: () => setPaymentTarget(invoice),
            });
        }

        // Delete is permitted only for DRAFT
        if (invoice.status === "draft") {
            actions.push({
                key: "delete",
                label: "Delete",
                icon: <Trash className={ICON} />,
                danger: true,
                onClick: () => handleDelete(invoice),
            });
        }

        return actions;
    };

    const getStatusBadge = (item: InvoiceSummary) => {
        if (item.is_overdue && item.days_overdue > 0) {
            return (
                <Badge variant="overdue">Overdue ({item.days_overdue} days)</Badge>
            );
        }
        const status = item.status.toLowerCase() as
            | "paid" | "sent" | "draft" | "partial" | "canceled";
        const labelMap: Record<string, string> = {
            paid: "Paid",
            sent: "Sent",
            partial: "Partial",
            canceled: "Canceled",
            draft: "Draft",
        };
        return <Badge variant={status}>{labelMap[status] ?? item.status}</Badge>;
    };

    // One tab per stored status. Each count is that single status, and its
    // filter (statusMap above) is the same status, so the tab number always
    // matches the rows shown, and the buckets sum to All.
    const TABS = [
        { key: "all", label: "All", count: counts.all },
        { key: "draft", label: "Draft", count: counts.draft },
        { key: "sent", label: "Sent", count: counts.sent },
        { key: "partial", label: "Partial", count: counts.partial },
        { key: "paid", label: "Paid", count: counts.paid },
        { key: "overdue", label: "Overdue", count: counts.overdue },
        { key: "canceled", label: "Canceled", count: counts.canceled },
    ];

    const columns = [
        {
            key: "customer_name",
            header: "Customer Name",
            render: (item: InvoiceSummary) => (
                <span
                    className="font-medium text-gray-800 max-w-40 truncate block"
                    title={item.customer_name}
                >
                    {item.customer_name}
                </span>
            ),
        },
        {
            key: "invoice_number",
            header: "Invoice No.",
            render: (item: InvoiceSummary) => (
                <span
                    className="text-gray-500 max-w-37.5 truncate block"
                    title={item.invoice_number}
                >
                    {item.invoice_number}
                </span>
            ),
        },
        {
            key: "transaction_date",
            header: "Date",
            render: (item: InvoiceSummary) => (
                <span className="text-gray-800 font-medium">{formatDate(item.transaction_date)}</span>
            ),
        },
        {
            key: "total_due",
            header: "Amount",
            render: (item: InvoiceSummary) => (
                <span className="text-gray-600">{formatCurrency(Number(item.total_due), item.currency)}</span>
            ),
        },
        {
            key: "balance_due",
            header: "Balance",
            render: (item: InvoiceSummary) => (
                <span className="text-gray-600">
                    {formatCurrency(Number(item.balance_due), item.currency)}
                </span>
            ),
        },
        {
            key: "status",
            header: "Status",
            render: (item: InvoiceSummary) => getStatusBadge(item),
        },
        {
            key: "actions",
            header: "Actions",
            className: "w-[120px]",
            render: (item: InvoiceSummary) => (
                <Dropdown items={getActions(item)} />
            ),
        },
    ];

    const nonDraftSelected = selection.selectedRows.some((invoice) => invoice.status !== "draft");

    const bulkActions: BulkAction[] = [
        {
            key: "download",
            label: "Download",
            icon: <Download className={ICON} />,
            onClick: () => void handleBulkDownload(),
        },
        {
            key: "mark-as-sent",
            label: "Mark as sent",
            icon: <CheckCircle className={ICON} />,
            onClick: handleBulkMarkAsSent,
            disabled: nonDraftSelected,
            title: nonDraftSelected ? "Only draft invoices can be marked as sent" : undefined,
        },
        {
            key: "delete",
            label: "Delete",
            icon: <Trash className={ICON} />,
            variant: "outline-danger",
            onClick: handleBulkDelete,
            disabled: nonDraftSelected,
            title: nonDraftSelected ? "Only draft invoices can be deleted" : undefined,
        },
    ];

    return (
        <div className="flex flex-col h-full space-y-6 font-sans">
            {error && (
                <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-danger">
                    {error}
                </div>
            )}

            {/* Main Table Card */}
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
                            placeholder="Search invoices"
                            value={search}
                            onSearchChange={setSearch}
                            className="w-full sm:w-70"
                        />
                        {/* <Button
                            variant="outline-secondary"
                            onClick={() => void handleExport()}
                            disabled={isExporting}
                        >
                            <Download  className={ICON} /> {isExporting ? "Exporting..." : "Export Excel"}
                        </Button> */}
                        <Button variant="primary" onClick={() => navigate("/invoices/add")}>
                            <Plus className={ICON} /> Create Invoice
                        </Button>
                    </div>
                </div>

                <BulkActionsBar
                    selectedCount={selection.selectedCount}
                    actions={bulkActions}
                    onClear={selection.clear}
                    isRunning={selection.isRunning}
                    noun="invoice"
                />

                {/* Table Area */}
                <div className="overflow-x-auto rounded-b-lg border border-white">
                    {isLoading ? (
                        <LoadingState message="Loading invoices..." />
                    ) : (
                        <Table
                            columns={columns}
                            data={invoices}
                            rowKey={invoiceKey}
                            emptyMessage="No invoices found."
                            selection={{
                                selectedKeys: selection.selectedKeys,
                                onChange: selection.setSelectedKeys,
                                rowLabel: (item) => item.invoice_number,
                            }}
                        />
                    )}
                </div>
            </div>

            {/* Pagination Footer */}
            <div className="py-3 px-4 border border-gray-200 mt-auto bg-white rounded-2xl ">
                <Pagination
                    currentPage={currentPage}
                    totalPages={totalPages}
                    perPage={perPage}
                    onPageChange={setCurrentPage}
                    onPerPageChange={setPerPage}
                />
            </div>

            {/* Record Payment Modal */}
            {paymentTarget && (
                <RecordPaymentModal
                    isOpen={true}
                    onClose={() => setPaymentTarget(null)}
                    entityId={paymentTarget.id}
                    entityType="invoice"
                    reference={paymentTarget.invoice_number}
                    balanceDue={Number(paymentTarget.balance_due)}
                    currency={paymentTarget.currency}
                    onSuccess={() => {
                        setPaymentTarget(null);
                        fetchInvoices();
                        fetchCounts();
                    }}
                />
            )}

            {/* Confirm Dialog */}
            {ConfirmDialog}
        </div>
    );
}
