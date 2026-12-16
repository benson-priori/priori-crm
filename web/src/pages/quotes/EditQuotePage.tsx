import { useParams } from "react-router-dom";

import { SalesEditor } from "@/components/documents/SalesEditor";
import { EditForCustomer } from "@/components/documents/WriteDocument";
import { getQuote, markQuoteSent, updateQuote } from "@/services/quotes";

export default function EditQuotePage() {
  const { id = "" } = useParams();
  return (
    <EditForCustomer
      key={id}
      path="quotes"
      id={id}
      load={getQuote}
      reference={({ quote_reference }) => quote_reference}
      locked="A quote stays as it is once it is accepted, invoiced or expired. You can duplicate it."
    >
      {(quote, customer) => (
        <SalesEditor
          path="quotes"
          saved={quote}
          reference={quote.rfq_rfp_number}
          customer={customer}
          save={(values) => updateQuote(quote, values)}
          issue={markQuoteSent}
        />
      )}
    </EditForCustomer>
  );
}
