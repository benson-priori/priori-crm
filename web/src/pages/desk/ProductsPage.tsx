import {
  ArrowUpDown,
  CircleCheck,
  CircleSlash,
  FileText,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import { ArrangeProductsDialog } from "@/components/sales-desk/ArrangeProductsDialog";
import { ProductDialog } from "@/components/sales-desk/ProductDialog";
import { ProductView } from "@/components/sales-desk/ProductView";
import { StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ListTable } from "@/components/ui/DataTable";
import { MoneyList } from "@/components/ui/Facts";
import { FilterSelect, ListToolbar } from "@/components/ui/ListFilters";
import { ActionMenu, type MenuItems } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useAction } from "@/hooks/useAction";
import { useList } from "@/hooks/useList";
import { ADD, useOpenParam } from "@/hooks/useOpenParam";
import { usePageLink } from "@/hooks/usePageLink";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  deleteProduct,
  getProduct,
  getProductCounts,
  setProductActive,
  type Product,
} from "@/services/products";

const PER = { seat: "a user, a month", service: "once, a unit" } as const;

export default function ProductsPage() {
  const { can } = useOrganisation();
  const manager = can({ role: "manager" });
  const link = usePageLink();
  const confirm = useConfirm();
  const { act } = useAction();
  const list = useList<Product>("products", {
    filters: ["status", "category"],
  });
  const narrowing = list.narrowing(["status"]);
  const counts = useResource(
    `products/counts?${JSON.stringify(narrowing)}`,
    (signal) => getProductCounts(narrowing, signal)
  );
  const viewing = useOpenParam("product");
  const adding = useOpenParam(ADD);
  const [editing, setEditing] = useState<Product>();
  const [arranging, setArranging] = useState(false);
  // Only read from the API when it is not on this page of the list.
  const listed = list.items.find(({ id }) => id === viewing.value);
  const fetched = useResource(
    viewing.value && !listed && !list.loading
      ? `products/${viewing.value}`
      : null,
    (signal) => getProduct(viewing.value ?? "", signal)
  );
  const viewed = listed ?? fetched.data;

  const refresh = () => {
    list.reload();
    counts.reload();
  };
  const quotesWith = ({ id }: Product) =>
    link(SECTIONS.deskQuotes, { productId: id });

  const setActive = async (product: Product, active: boolean) => {
    const done = await act(
      product.id,
      () => setProductActive(product.id, active),
      active
        ? `${product.name} can be put on quotes.`
        : `${product.name} is no longer offered on new quotes.`
    );
    if (done) refresh();
  };
  const remove = async (product: Product) => {
    const yes = await confirm({
      title: `Delete ${product.name}?`,
      body: "It leaves the catalogue for good. One that is on a quote or an invoice cannot be deleted. Deactivate it instead.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      product.id,
      () => deleteProduct(product.id),
      `${product.name} is deleted.`
    );
    if (done) refresh();
  };

  const items = (product: Product): MenuItems => {
    const quotes = quotesWith(product);
    const active = product.status === "active";
    return [
      manager && {
        label: "Edit",
        icon: Pencil,
        onSelect: () => setEditing(product),
      },
      quotes !== undefined && {
        label: "Quotes with it",
        icon: FileText,
        to: quotes,
      },
      manager && {
        label: active ? "Deactivate" : "Activate",
        icon: active ? CircleSlash : CircleCheck,
        onSelect: () => void setActive(product, !active),
      },
      manager && { separator: true },
      manager && {
        label: "Delete",
        icon: Trash2,
        danger: true,
        onSelect: () => void remove(product),
      },
    ];
  };

  const add = manager && (
    <Button variant="primary" icon={Plus} onClick={() => adding.open("1")}>
      Add product
    </Button>
  );
  const categories = counts.data?.categories ?? [];

  return (
    <>
      <PageHeader
        title="Products"
        description="What you sell and its price, before tax"
        actions={
          manager && (
            <>
              <Button icon={ArrowUpDown} onClick={() => setArranging(true)}>
                Arrange
              </Button>
              {add}
            </>
          )
        }
      />
      <ListToolbar
        list={list}
        searchLabel="Search products"
        tabs={[
          { value: "", label: "All", count: counts.data?.all },
          { value: "active", label: "Active", count: counts.data?.active },
          {
            value: "inactive",
            label: "Inactive",
            count: counts.data?.inactive,
          },
        ]}
      >
        {categories.length > 1 && (
          <FilterSelect
            list={list}
            name="category"
            label="Category"
            all="All categories"
            options={categories.map((value) => ({ value, label: value }))}
          />
        )}
      </ListToolbar>
      <ListTable
        label="Products"
        list={list}
        rowKey={({ id }) => id}
        rowLink={({ id }) => viewing.address(id)}
        columns={[
          {
            key: "name",
            header: "Product",
            cell: ({ name, description }) => (
              <span className="block max-w-110 min-w-0 break-words">
                {name}
                {description && (
                  <span className="line-clamp-2 text-xs font-normal text-muted">
                    {description}
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "category",
            header: "Category",
            cell: ({ category }) => category,
          },
          {
            key: "price",
            header: "Price",
            align: "end",
            cell: ({ price_list, kind }) => (
              <span className="max-md:text-end">
                <MoneyList
                  amounts={price_list.map(({ currency, price }) => ({
                    currency,
                    amount: price,
                  }))}
                />
                <span className="text-xs text-muted">{PER[kind]}</span>
              </span>
            ),
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status }) => (
              <StatusBadge kind="product" status={status} />
            ),
          },
        ]}
        actions={(product) => (
          <ActionMenu
            label={`Actions for ${product.name}`}
            items={items(product)}
          />
        )}
        empty={{
          title: "No products yet",
          message: "Add what you sell, to put it on quotes with its price.",
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />

      {viewed && viewing.value && (
        <ProductView
          product={viewed}
          quotesTo={quotesWith(viewed)}
          onEdit={
            manager
              ? () => {
                  viewing.close();
                  setEditing(viewed);
                }
              : undefined
          }
          onClose={viewing.close}
        />
      )}
      {manager && (adding.value || editing) && (
        <ProductDialog
          product={editing}
          categories={categories}
          onClose={() => {
            setEditing(undefined);
            if (adding.value) adding.close();
          }}
          onSaved={() => {
            setEditing(undefined);
            if (adding.value) adding.close();
            refresh();
          }}
        />
      )}
      {arranging && (
        <ArrangeProductsDialog
          onClose={() => setArranging(false)}
          onSaved={() => {
            setArranging(false);
            refresh();
          }}
        />
      )}
    </>
  );
}
