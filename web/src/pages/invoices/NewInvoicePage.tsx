import { SalesEditor } from "@/components/documents/SalesEditor";
import { NewForCustomer } from "@/components/documents/WriteDocument";
import { createInvoice, markInvoiceSent } from "@/services/invoices";

export default function NewInvoicePage() {
  return (
    <NewForCustomer title="New invoice">
      {(customer) => (
        <SalesEditor
          path="invoices"
          customer={customer}
          save={createInvoice}
          issue={markInvoiceSent}
        />
      )}
    </NewForCustomer>
  );
}
