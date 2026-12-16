import { useParams } from "react-router-dom";

import { SalesEditor } from "@/components/documents/SalesEditor";
import { EditForCustomer } from "@/components/documents/WriteDocument";
import {
  getInvoice,
  markInvoiceSent,
  updateInvoice,
} from "@/services/invoices";

export default function EditInvoicePage() {
  const { id = "" } = useParams();
  return (
    <EditForCustomer
      key={id}
      path="invoices"
      id={id}
      load={getInvoice}
      reference={({ invoice_reference }) => invoice_reference}
      locked="An invoice stays as it is once it has a payment or is cancelled."
    >
      {(invoice, customer) => (
        <SalesEditor
          path="invoices"
          saved={invoice}
          reference={invoice.rfq_number}
          customer={customer}
          save={(values) => updateInvoice(invoice, values)}
          issue={markInvoiceSent}
        />
      )}
    </EditForCustomer>
  );
}
