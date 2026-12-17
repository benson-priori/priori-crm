import { useSearchParams } from "react-router-dom";

import { SalesQuoteEditor } from "@/components/sales-desk/SalesQuoteEditor";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { getDeal } from "@/services/deals";

/** The address can say which deal it is for: `?deal=<id>`. */
export default function NewQuotePage() {
  const [params] = useSearchParams();
  const id = params.get("deal");
  const deal = useResource(id && `deals/${id}`, (signal) =>
    getDeal(id ?? "", signal)
  );
  return (
    <>
      <PageHeader title="New quote" />
      {id ? (
        <ResourceView resource={deal}>
          {(found) => (
            <SalesQuoteEditor
              deal={found.status === "open" ? found : undefined}
            />
          )}
        </ResourceView>
      ) : (
        <SalesQuoteEditor deal={undefined} />
      )}
    </>
  );
}
