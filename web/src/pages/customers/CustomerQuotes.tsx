import { useCustomerOutlet } from "@/components/customers/customer-outlet";
import { QuoteList } from "@/components/quotes/QuoteList";

export default function CustomerQuotes() {
  const { detail } = useCustomerOutlet();
  return <QuoteList customerId={detail.customer.id} />;
}
