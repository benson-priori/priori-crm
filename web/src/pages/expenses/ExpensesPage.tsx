import { Plus } from "lucide-react";

import { ExpenseList } from "@/components/expenses/ExpenseList";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";

export default function ExpensesPage() {
  return (
    <ExpenseList
      header={(add) => (
        <PageHeader
          title="Expenses"
          description="The bills you get from vendors, and what is still to be paid"
          actions={
            add && (
              <Button variant="primary" icon={Plus} onClick={add}>
                Add expense
              </Button>
            )
          }
        />
      )}
    />
  );
}
