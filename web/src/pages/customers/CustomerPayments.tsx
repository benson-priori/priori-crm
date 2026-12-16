import { useCustomerOutlet } from "@/components/customers/customer-outlet";
import { PaymentList } from "@/components/payments/PaymentList";

export default function CustomerPayments() {
  const { detail, reload } = useCustomerOutlet();
  return <PaymentList customerId={detail.customer.id} onChanged={reload} />;
}
