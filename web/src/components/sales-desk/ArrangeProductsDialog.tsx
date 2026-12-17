import { ArrowDown, ArrowUp } from "lucide-react";
import { useState } from "react";

import { IconButton } from "@/components/ui/Button";
import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { ResourceView } from "@/components/ui/States";
import { useAction } from "@/hooks/useAction";
import { useResource } from "@/hooks/useResource";
import { moved } from "@/lib/sales-desk/order";
import {
  getAllProducts,
  orderProducts,
  type Product,
} from "@/services/products";

/** Sets the order of the catalogue, which the choices on a quote follow. */
export function ArrangeProductsDialog({
  onClose,
  onSaved,
}: {
  onClose: () => void;
  onSaved: () => void;
}) {
  const loaded = useResource("products/all", getAllProducts);
  const { busy, act } = useAction();
  const [order, setOrder] = useState<readonly Product[]>();
  const shown = order ?? loaded.data ?? [];

  const save = async () => {
    const done =
      !order ||
      (await act(
        "order",
        () => orderProducts(order.map(({ id }) => id)),
        "The order is saved."
      ));
    if (done) onSaved();
  };

  return (
    <Dialog
      title="Arrange products"
      onClose={onClose}
      busy={Boolean(busy)}
      footer={
        <DialogActions
          confirmLabel="Save order"
          onCancel={onClose}
          onConfirm={() => void save()}
          pending={Boolean(busy)}
        />
      }
    >
      <ResourceView resource={loaded}>
        {() => (
          <ol className="flex flex-col gap-1">
            {shown.map(({ id, name, category }, index) => (
              <li
                key={id}
                className="flex items-center gap-2 rounded-button bg-band px-3 py-1.5"
              >
                <span className="min-w-0 flex-1 truncate text-sm text-head">
                  {name}
                  <span className="ms-2 text-xs text-muted">{category}</span>
                </span>
                <IconButton
                  size="sm"
                  icon={ArrowUp}
                  label={`Move ${name} up`}
                  disabled={index === 0}
                  onClick={() => setOrder(moved(shown, index, index - 1))}
                />
                <IconButton
                  size="sm"
                  icon={ArrowDown}
                  label={`Move ${name} down`}
                  disabled={index === shown.length - 1}
                  onClick={() => setOrder(moved(shown, index, index + 1))}
                />
              </li>
            ))}
          </ol>
        )}
      </ResourceView>
    </Dialog>
  );
}
