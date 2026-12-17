import { useCustomerOutlet } from "@/components/customers/customer-outlet";
import { InvoiceList } from "@/components/invoices/InvoiceList";

export default function CustomerInvoices() {
  const { detail, reload } = useCustomerOutlet();
  return <InvoiceList customerId={detail.customer.id} onChanged={reload} />;
}
