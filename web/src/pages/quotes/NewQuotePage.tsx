import { SalesEditor } from "@/components/documents/SalesEditor";
import { NewForCustomer } from "@/components/documents/WriteDocument";
import { createQuote, markQuoteSent } from "@/services/quotes";

export default function NewQuotePage() {
  return (
    <NewForCustomer title="New quote">
      {(customer) => (
        <SalesEditor
          path="quotes"
          customer={customer}
          save={createQuote}
          issue={markQuoteSent}
        />
      )}
    </NewForCustomer>
  );
}
