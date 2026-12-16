/**
 * Products.
 *
 * The product catalogue used by Sales Desk quoting. Everyone can read it;
 * admins and managers add, edit, activate, deactivate, reorder and delete.
 * Prices are US dollars and the derived columns are the API's (money is never
 * computed in the browser).
 */

import { ICON } from "@/components/layout/sidebar-styles";
import { ProductModal } from "@/components/modals/ProductModal";
import { Badge } from "@/components/ui/Badge";
import { BulkActionsBar, type BulkAction } from "@/components/ui/BulkActionsBar";
import { Button } from "@/components/ui/Button";
import { Dropdown, type DropdownItem } from "@/components/ui/Dropdown";
import { FilterTabs } from "@/components/ui/FilterTabs";
import { LoadingState } from "@/components/ui/LoadingState";
import { SearchInput } from "@/components/ui/SearchInput";
import { Table, type Column } from "@/components/ui/Table";
import { useCanEditOwner } from "@/hooks/auth-context";
import { useConfirm } from "@/hooks/useConfirm";
import {
    bulkResultMessage,
    useTableSelection,
    type BulkActionResult,
} from "@/hooks/useTableSelection";
import { ApiError } from "@/lib/api";
import { formatDeskMoney, formatQuoteMoney, getSalesPricing } from "@/services/salesDeskApi";
import {
    activateProduct,
    deactivateProduct,
    deleteProduct,
    getProductCounts,
    getProducts,
    reorderProducts,
    type Product,
    type ProductStatus,
    type ProductStatusCounts,
} from "@/services/productsApi";
import {
    ArrowDown,
    ArrowUp,
    Ban,
    CheckCircle,
    Pencil,
    Plus,
    Trash,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { DiscountDialog } from "./DiscountDialog";

const CELL_CLASS = "";
const productKey = (item: Product) => item.id;

export default function SalesDeskProductsPage() {
    const canEdit = useCanEditOwner();
    const [activeTab, setActiveTab] = useState("all");
    const [search, setSearch] = useState("");
    const [products, setProducts] = useState<Product[]>([]);
    const [counts, setCounts] = useState<ProductStatusCounts>({ all: 0, active: 0, inactive: 0 });
    const [discount, setDiscount] = useState<number | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const [isModalOpen, setIsModalOpen] = useState(false);
    const [editProduct, setEditProduct] = useState<Product | null>(null);
    const [isDiscountOpen, setIsDiscountOpen] = useState(false);
    const [isReordering, setIsReordering] = useState(false);

    const { showConfirm, ConfirmDialog } = useConfirm();
    const selection = useTableSelection<Product>({ rows: products, rowKey: productKey });

    const fetchProducts = useCallback(async () => {
        setIsLoading(true);
        try {
            const data = await getProducts({
                status: activeTab === "all" ? undefined : (activeTab as ProductStatus),
                search: search || undefined,
                page: 1,
                per_page: 100,
            });
            setProducts(data.items);
            setError(null);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed to load products");
        } finally {
            setIsLoading(false);
        }
    }, [activeTab, search]);

    const fetchCounts = useCallback(async () => {
        try {
            setCounts(await getProductCounts(search || undefined));
        } catch (err) {
            console.error("Failed to fetch counts:", err);
        }
    }, [search]);

    const fetchDiscount = useCallback(async () => {
        try {
            setDiscount((await getSalesPricing()).annual_discount_percent);
        } catch (err) {
            console.error("Failed to fetch the annual discount:", err);
        }
    }, []);

    const refreshAll = useCallback(() => {
        void fetchProducts();
        void fetchCounts();
    }, [fetchProducts, fetchCounts]);

    useEffect(() => {
        void (async () => { await fetchProducts(); })();
    }, [fetchProducts]);

    useEffect(() => {
        void (async () => { await fetchCounts(); })();
    }, [fetchCounts]);

    useEffect(() => {
        void (async () => { await fetchDiscount(); })();
    }, [fetchDiscount]);

    const messageOf = (err: unknown, fallback: string) =>
        err instanceof Error ? err.message : fallback;

    const handleAdd = () => {
        setEditProduct(null);
        setIsModalOpen(true);
    };

    const handleEdit = (product: Product) => {
        setEditProduct(product);
        setIsModalOpen(true);
    };

    const handleActivate = async (product: Product) => {
        try {
            await activateProduct(product.id);
            refreshAll();
            setError(null);
        } catch (err) {
            setError(messageOf(err, "Failed to activate product"));
        }
    };

    const handleDeactivate = (product: Product) => {
        showConfirm({
            title: "Deactivate product?",
            description:
                "New quotes can no longer pick it; existing quotes keep it. You can activate it again at any time.",
            confirmLabel: "Yes, deactivate product",
            onConfirm: async () => {
                try {
                    await deactivateProduct(product.id);
                    refreshAll();
                    setError(null);
                } catch (err) {
                    setError(messageOf(err, "Failed to deactivate product"));
                }
            },
        });
    };

    const handleDelete = (product: Product) => {
        showConfirm({
            title: "Delete Product?",
            description:
                "Are you sure you want to delete this product? This will permanently remove the product and cannot be undone.",
            confirmLabel: "Yes, delete product",
            variant: "danger",
            onConfirm: async () => {
                try {
                    await deleteProduct(product.id);
                    refreshAll();
                    setError(null);
                } catch (err) {
                    const msg = messageOf(err, "Failed to delete product");
                    setError(
                        err instanceof ApiError && err.status === 409
                            ? `${msg} Deactivate it instead.`
                            : msg
                    );
                }
            },
        });
    };

    /*
     * Reordering is offered only on the unfiltered "All" view, where the rows
     * on screen are the whole catalogue in order: the product swaps places
     * with the row next to it and the full id list is sent. One request at a
     * time.
     */
    const canReorder = activeTab === "all" && !search;

    const handleMove = async (product: Product, direction: -1 | 1) => {
        if (isReordering || !canReorder) return;
        const ids = products.map((item) => item.id);
        const from = ids.indexOf(product.id);
        const to = from + direction;
        if (from === -1 || to < 0 || to >= ids.length) return;
        [ids[from], ids[to]] = [ids[to], ids[from]];
        setIsReordering(true);
        try {
            await reorderProducts(ids);
            setError(null);
        } catch (err) {
            setError(messageOf(err, "Failed to reorder products"));
        } finally {
            setIsReordering(false);
            refreshAll();
        }
    };

    const handleBulkComplete = (result: BulkActionResult) => {
        refreshAll();
        const message = bulkResultMessage(result, "product");
        if (message) setError(message);
    };

    const handleBulkActivate = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Activate products?",
            description: `Are you sure you want to activate ${count} product${count === 1 ? "" : "s"}?`,
            confirmLabel: "Yes, activate",
            onConfirm: async () => {
                const result = await selection.runBulk((product) => activateProduct(product.id));
                handleBulkComplete(result);
            },
        });
    };

    const handleBulkDeactivate = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Deactivate products?",
            description: `Are you sure you want to deactivate ${count} product${count === 1 ? "" : "s"}? New quotes can no longer pick them; existing quotes keep them.`,
            confirmLabel: "Yes, deactivate",
            onConfirm: async () => {
                const result = await selection.runBulk((product) => deactivateProduct(product.id));
                handleBulkComplete(result);
            },
        });
    };

    const handleBulkDelete = () => {
        const count = selection.selectedCount;
        showConfirm({
            title: "Delete products?",
            description: `Are you sure you want to delete ${count} product${count === 1 ? "" : "s"}? This action cannot be undone.`,
            confirmLabel: "Yes, delete them",
            variant: "danger",
            onConfirm: async () => {
                let inUse = 0;
                const result = await selection.runBulk(async (product) => {
                    try {
                        await deleteProduct(product.id);
                    } catch (err) {
                        if (err instanceof ApiError && err.status === 409) inUse += 1;
                        throw err;
                    }
                });
                refreshAll();
                const message = bulkResultMessage(result, "product");
                if (message) {
                    setError(
                        inUse > 0
                            ? `${message} ${inUse === 1 ? "One product is" : `${inUse} products are`} in use and cannot be deleted. Deactivate ${inUse === 1 ? "it" : "them"} instead.`
                            : message
                    );
                }
            },
        });
    };

    const getActions = (product: Product): DropdownItem[] => {
        const index = products.findIndex((item) => item.id === product.id);
        const actions: DropdownItem[] = [
            {
                key: "edit",
                label: "Edit",
                icon: <Pencil className={ICON} />,
                onClick: () => handleEdit(product),
            },
        ];

        if (canReorder && !isReordering && index > 0) {
            actions.push({
                key: "move-up",
                label: "Move up",
                icon: <ArrowUp className={ICON} />,
                onClick: () => void handleMove(product, -1),
            });
        }
        if (canReorder && !isReordering && index < products.length - 1) {
            actions.push({
                key: "move-down",
                label: "Move down",
                icon: <ArrowDown className={ICON} />,
                onClick: () => void handleMove(product, 1),
            });
        }

        if (product.status === "inactive") {
            actions.push({
                key: "activate",
                label: "Activate",
                icon: <CheckCircle className={ICON} />,
                onClick: () => void handleActivate(product),
            });
        } else {
            actions.push({
                key: "deactivate",
                label: "Deactivate",
                icon: <Ban className={ICON} />,
                onClick: () => handleDeactivate(product),
            });
        }

        actions.push({
            key: "delete",
            label: "Delete",
            icon: <Trash className={ICON} />,
            danger: true,
            onClick: () => handleDelete(product),
        });

        return actions;
    };

    const TABS = [
        { key: "all", label: "All", count: counts.all },
        { key: "active", label: "Active", count: counts.active },
        { key: "inactive", label: "Inactive", count: counts.inactive },
    ];

    const columns: Column<Product>[] = [
        {
            key: "name",
            header: "Product",
            className: CELL_CLASS,
            render: (row) => <span className="text-sd-ink">{row.name}</span>,
        },
        {
            key: "monthly",
            header: "Monthly / seat",
            className: CELL_CLASS,
            render: (row) => (
                <span className="text-sd-muted">
                    {formatQuoteMoney(Number(row.usd_price), "USD")}
                    {row.kind === "service" && " one-off"}
                </span>
            ),
        },
        {
            key: "annual",
            header: "Annual / seat",
            className: CELL_CLASS,
            render: (row) => (
                <span className="text-sd-muted">
                    {row.usd_per_seat_year
                        ? formatQuoteMoney(Number(row.usd_per_seat_year), "USD")
                        : "—"}
                </span>
            ),
        },
        {
            key: "arr",
            header: "10-seat ARR",
            className: CELL_CLASS,
            render: (row) => (
                <span className="font-bold text-sd-ink">
                    {row.usd_ten_seat_arr
                        ? formatDeskMoney(Number(row.usd_ten_seat_arr))
                        : "—"}
                </span>
            ),
        },
        {
            key: "status",
            header: "Status",
            render: (row) => (
                <Badge variant={row.status}>
                    {row.status.charAt(0).toUpperCase() + row.status.slice(1)}
                </Badge>
            ),
        },
        ...(canEdit
            ? [
                  {
                      key: "actions",
                      header: "Actions",
                      className: "w-[120px]",
                      render: (row: Product) => <Dropdown items={getActions(row)} />,
                  },
              ]
            : []),
    ];

    const activeSelected = selection.selectedRows.some((product) => product.status === "active");
    const inactiveSelected = selection.selectedRows.some((product) => product.status === "inactive");

    const bulkActions: BulkAction[] = [
        {
            key: "activate",
            label: "Activate",
            icon: <CheckCircle className={ICON} />,
            onClick: handleBulkActivate,
            disabled: activeSelected,
            title: activeSelected ? "Only inactive products can be activated" : undefined,
        },
        {
            key: "deactivate",
            label: "Deactivate",
            icon: <Ban className={ICON} />,
            onClick: handleBulkDeactivate,
            disabled: inactiveSelected,
            title: inactiveSelected ? "Only active products can be deactivated" : undefined,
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
        <div className="flex flex-col h-full space-y-4 font-sans">
            {error && (
                <div role="alert" className="p-4 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                    {error}
                </div>
            )}

            <section className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col gap-4">
                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <h2 className="text-[16px] font-semibold tracking-normal leading-7.5 text-content-primary">
                        Product catalogue
                    </h2>
                    {discount !== null && (
                        <div className="flex items-center gap-4">
                            <span className="text-sd-muted">Annual billing discount: {discount}%</span>
                            {canEdit && (
                                <Button
                                    variant="outline-secondary"
                                    size="sm"
                                    onClick={() => setIsDiscountOpen(true)}
                                >
                                    <Pencil className={ICON} /> Edit
                                </Button>
                            )}
                        </div>
                    )}
                </div>

                <div className="flex flex-col xl:flex-row xl:flex-wrap justify-between items-start xl:items-center gap-4">
                    <FilterTabs tabs={TABS} activeTab={activeTab} onTabChange={setActiveTab} />

                    <div className="flex items-center gap-4 w-full xl:w-auto">
                        <SearchInput
                            placeholder="Search product"
                            value={search}
                            onSearchChange={setSearch}
                            className="w-full sm:w-70"
                        />
                        {canEdit && (
                            <Button variant="primary" className="h-control" onClick={handleAdd}>
                                <Plus className={ICON} /> Add Product
                            </Button>
                        )}
                    </div>
                </div>

                {canEdit && (
                    <BulkActionsBar
                        selectedCount={selection.selectedCount}
                        actions={bulkActions}
                        onClear={selection.clear}
                        isRunning={selection.isRunning}
                        noun="product"
                    />
                )}

                <div className="overflow-x-auto rounded-b-lg border border-white">
                    {isLoading ? (
                        <LoadingState message="Loading products..." />
                    ) : (
                        <Table
                            columns={columns}
                            data={products}
                            rowKey={productKey}
                            emptyMessage="No products found."
                            selection={
                                canEdit
                                    ? {
                                          selectedKeys: selection.selectedKeys,
                                          onChange: selection.setSelectedKeys,
                                          rowLabel: (item) => item.name,
                                      }
                                    : undefined
                            }
                        />
                    )}
                </div>
            </section>

            <ProductModal
                isOpen={isModalOpen}
                onClose={() => setIsModalOpen(false)}
                product={editProduct}
                onSuccess={refreshAll}
            />
            {discount !== null && isDiscountOpen && (
                <DiscountDialog
                    isOpen={isDiscountOpen}
                    onClose={() => setIsDiscountOpen(false)}
                    currentPercent={discount}
                    onSaved={() => void fetchDiscount()}
                />
            )}
            {ConfirmDialog}
        </div>
    );
}
