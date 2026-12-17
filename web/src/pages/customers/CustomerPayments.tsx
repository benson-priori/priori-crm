import { useCustomerOutlet } from "@/components/customers/customer-outlet";
import { ReceivedPayments } from "@/components/invoices/ReceivedPayments";

export default function CustomerPayments() {
  const { detail, reload } = useCustomerOutlet();
  return <ReceivedPayments customerId={detail.customer.id} onChanged={reload} />;
}
