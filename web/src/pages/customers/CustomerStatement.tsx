import { useCustomerOutlet } from "@/components/customers/customer-outlet";
import { customerStatement } from "@/components/customers/customer-statement";
import { StatementPanel } from "@/components/statements/StatementPanel";

export default function CustomerStatement() {
  const { detail } = useCustomerOutlet();
  return <StatementPanel source={customerStatement(detail)} />;
}
