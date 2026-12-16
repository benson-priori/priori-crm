import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { getCustomer, type Customer } from "@/services/customers";

/** A page to write a new one. `?customer=` starts it for that customer. */
export function NewForCustomer({
  title,
  children,
}: {
  title: string;
  children: (customer: Customer | undefined) => ReactNode;
}) {
  const [params] = useSearchParams();
  const id = params.get("customer");
  const customer = useResource(id && `customers/${id}`, (signal) =>
    getCustomer(id ?? "", signal)
  );
  return (
    <>
      <PageHeader title={title} />
      {id ? (
        <ResourceView resource={customer}>
          {({ customer: found }) => children(found)}
        </ResourceView>
      ) : (
        children(undefined)
      )}
    </>
  );
}

/** A page to change a saved one, with the customer it is for. */
export function EditForCustomer<
  T extends { id: string; customer_id: string; is_editable: boolean },
>({
  path,
  load,
  id,
  reference,
  locked,
  children,
}: {
  path: "quotes" | "invoices";
  load: (id: string, signal: AbortSignal) => Promise<T>;
  id: string;
  reference: (document: T) => string;
  /** Why this one can no longer be changed. */
  locked: string;
  children: (document: T, customer: Customer) => ReactNode;
}) {
  const loaded = useResource(`${path}/${id}/edit`, async (signal) => {
    const document = await load(id, signal);
    const { customer } = await getCustomer(document.customer_id, signal);
    return { document, customer };
  });
  return (
    <ResourceView resource={loaded}>
      {({ document, customer }) => {
        const name = reference(document);
        return (
          <>
            <PageHeader title={`Edit ${name}`} />
            {document.is_editable ? (
              children(document, customer)
            ) : (
              <div className="rounded-card bg-surface shadow-card">
                <EmptyState
                  title={`${name} cannot be changed`}
                  message={locked}
                  action={
                    <ButtonLink to={`/${path}/${id}`}>
                      Go back to {name}
                    </ButtonLink>
                  }
                />
              </div>
            )}
          </>
        );
      }}
    </ResourceView>
  );
}
