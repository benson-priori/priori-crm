import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { getCustomer, type Customer } from "@/services/customers";
import type { DocumentPath } from "@/services/documents";
import { getVendor, type Vendor } from "@/services/vendors";

const customerOf = async (id: string, signal: AbortSignal) =>
  (await getCustomer(id, signal)).customer;

/**
 * A page to write a new one. The address can say who it is for, such as
 * `?customer=<id>`.
 */
function NewDocument<Party>({
  title,
  parameter,
  load,
  children,
}: {
  title: string;
  parameter: string;
  load: (id: string, signal: AbortSignal) => Promise<Party>;
  children: (party: Party | undefined) => ReactNode;
}) {
  const [params] = useSearchParams();
  const id = params.get(parameter);
  const party = useResource(id && `${parameter}/${id}`, (signal) =>
    load(id ?? "", signal)
  );
  return (
    <>
      <PageHeader title={title} />
      {id ? (
        <ResourceView resource={party}>{children}</ResourceView>
      ) : (
        children(undefined)
      )}
    </>
  );
}

export const NewForCustomer = (props: {
  title: string;
  children: (customer: Customer | undefined) => ReactNode;
}) => <NewDocument {...props} parameter="customer" load={customerOf} />;

export const NewForVendor = (props: {
  title: string;
  children: (vendor: Vendor | undefined) => ReactNode;
}) => <NewDocument {...props} parameter="vendor" load={getVendor} />;

interface EditProps<Saved, Party> {
  path: DocumentPath;
  load: (id: string, signal: AbortSignal) => Promise<Saved>;
  id: string;
  reference: (document: Saved) => string;
  /** Why this one can no longer be changed. */
  locked: string;
  children: (document: Saved, party: Party) => ReactNode;
}

/** A page to change a saved one, with who it is for. */
function EditDocument<
  Saved extends { id: string; is_editable: boolean },
  Party,
>({
  path,
  load,
  loadParty,
  id,
  reference,
  locked,
  children,
}: EditProps<Saved, Party> & {
  loadParty: (document: Saved, signal: AbortSignal) => Promise<Party>;
}) {
  const loaded = useResource(`${path}/${id}/edit`, async (signal) => {
    const document = await load(id, signal);
    return { document, party: await loadParty(document, signal) };
  });
  return (
    <ResourceView resource={loaded}>
      {({ document, party }) => {
        const name = reference(document);
        return (
          <>
            <PageHeader title={`Edit ${name}`} />
            {document.is_editable ? (
              children(document, party)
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

export const EditForCustomer = <
  Saved extends { id: string; customer_id: string; is_editable: boolean },
>(
  props: EditProps<Saved, Customer>
) => (
  <EditDocument
    {...props}
    loadParty={({ customer_id }, signal) => customerOf(customer_id, signal)}
  />
);

export const EditForVendor = <
  Saved extends { id: string; vendor_id: string; is_editable: boolean },
>(
  props: EditProps<Saved, Vendor>
) => (
  <EditDocument
    {...props}
    loadParty={({ vendor_id }, signal) => getVendor(vendor_id, signal)}
  />
);
