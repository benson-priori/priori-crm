import { Pencil } from "lucide-react";

import { StatusBadge } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Money } from "@/components/ui/Figures";
import { optionLabel } from "@/lib/settings/options";
import { LIST_CURRENCY, PRODUCT_KINDS } from "@/lib/sales-desk/product-form";
import type { Product } from "@/services/products";

/** A product with its price in every currency. */
export function ProductView({
  product,
  quotesTo,
  onEdit,
  onClose,
}: {
  product: Product;
  /** The quotes it is on, for who may see them. */
  quotesTo: string | undefined;
  /** For managers and admins. */
  onEdit: (() => void) | undefined;
  onClose: () => void;
}) {
  return (
    <Dialog
      title={product.name}
      wide
      onClose={onClose}
      footer={
        <>
          {quotesTo && <ButtonLink to={quotesTo}>Quotes with it</ButtonLink>}
          {onEdit && (
            <Button variant="primary" icon={Pencil} onClick={onEdit}>
              Edit
            </Button>
          )}
          {!quotesTo && !onEdit && <Button onClick={onClose}>Close</Button>}
        </>
      }
    >
      <div className="flex flex-wrap items-center gap-2.5 text-sm text-muted">
        <StatusBadge kind="product" status={product.status} />
        {product.category} · {optionLabel(PRODUCT_KINDS, product.kind)}
      </div>
      {product.description && (
        <p className="text-sm break-words whitespace-pre-line">
          {product.description}
        </p>
      )}
      <DataTable
        label="Prices"
        rows={product.price_list}
        rowKey={({ currency }) => currency}
        columns={[
          { key: "currency", header: "Currency", cell: (row) => row.currency },
          {
            key: "price",
            header: "Price",
            align: "end",
            cell: ({ price, currency }) => (
              <Money amount={price} currency={currency} />
            ),
          },
          {
            key: "how",
            header: "Set how",
            cell: ({ fixed, currency }) =>
              currency === LIST_CURRENCY
                ? "List price"
                : fixed
                  ? "Fixed"
                  : `Converted from ${LIST_CURRENCY}`,
          },
        ]}
      />
    </Dialog>
  );
}
