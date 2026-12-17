import { useParams } from "react-router-dom";

import { EditForVendor } from "@/components/documents/WriteDocument";
import { PurchaseOrderEditor } from "@/components/purchase-orders/PurchaseOrderEditor";
import {
  getPurchaseOrder,
  updatePurchaseOrder,
} from "@/services/purchase-orders";

export default function EditPurchaseOrderPage() {
  const { id = "" } = useParams();
  return (
    <EditForVendor
      key={id}
      path="purchase-orders"
      id={id}
      load={getPurchaseOrder}
      reference={({ po_reference }) => po_reference}
      locked="An order stays as it is once it is approved or cancelled."
    >
      {(order, vendor) => (
        <PurchaseOrderEditor
          saved={order}
          vendor={vendor}
          save={(values) => updatePurchaseOrder(order, values)}
        />
      )}
    </EditForVendor>
  );
}
