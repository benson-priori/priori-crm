import type { ReactNode } from "react";

import type { PaymentSide } from "@/components/payments/sides";
import { Badge } from "@/components/ui/Badge";
import { ListTable } from "@/components/ui/DataTable";
import { DateText, Money } from "@/components/ui/Figures";
import {
  CurrencyFilter,
  DateFilter,
  FilterSelect,
  ListToolbar,
} from "@/components/ui/ListFilters";
import { ActionMenu } from "@/components/ui/Menu";
import { Pagination } from "@/components/ui/Pagination";
import type { List } from "@/hooks/useList";
import { usePaymentVoiding } from "@/hooks/usePaymentVoiding";
import { methodLabel, PAYMENT_METHODS } from "@/lib/payments";

/** A payment in a list, whether it came in or went out. */
export interface ListedPayment {
  id: string;
  payment_number?: string | null;
  payment_date: string;
  payment_method: string;
  reference?: string | null;
  amount: string;
  currency: string;
  voided_at?: string | null;
  void_reason?: string | null;
}

/** A list of payments with its filters. The caller loads it. */
export function PaymentList<T extends ListedPayment>({
  side,
  list,
  document,
  party,
  onVoided,
  empty,
}: {
  side: PaymentSide;
  list: List<T>;
  /** The invoice or expense it is for. */
  document: (payment: T) => { id: string; reference: string; to: string };
  /** Whose it is. Left out on the page of one customer or vendor. */
  party?: { header: string; name: (payment: T) => string } | undefined;
  /** The list is loaded again by itself. */
  onVoided?: () => void;
  empty: { title: string; message?: string; action?: ReactNode };
}) {
  const voiding = usePaymentVoiding(side, () => {
    list.reload();
    onVoided?.();
  });
  return (
    <>
      <ListToolbar
        list={list}
        searchLabel="Search payments"
        tabs={[
          { value: "", label: side.done },
          { value: "voided", label: "Voided" },
        ]}
        tabName="state"
        tabsLabel="Which payments"
      >
        <FilterSelect
          list={list}
          name="method"
          label="Method"
          all="All methods"
          options={PAYMENT_METHODS}
        />
        <CurrencyFilter list={list} />
        <DateFilter list={list} />
      </ListToolbar>
      <ListTable
        label="Payments"
        list={list}
        rowKey={({ id }) => id}
        rowLink={(payment) => document(payment).to}
        columns={[
          {
            key: "number",
            header: "Payment",
            cell: (payment) => (
              <span>
                {payment.payment_number ?? "Payment"}{" "}
                {payment.voided_at && <Badge tone="bad">Voided</Badge>}
                <span className="block text-xs font-normal text-muted">
                  for {document(payment).reference}
                </span>
              </span>
            ),
          },
          ...(party
            ? [{ key: "party", header: party.header, cell: party.name }]
            : []),
          {
            key: "date",
            header: side.done,
            cell: ({ payment_date }) => <DateText value={payment_date} />,
          },
          {
            key: "method",
            header: "Method",
            cell: ({ payment_method, reference, void_reason }) => (
              <span className="min-w-0 max-md:text-end">
                {methodLabel(payment_method)}
                {reference && (
                  <span className="block text-xs break-all text-muted">
                    {reference}
                  </span>
                )}
                {void_reason && (
                  <span className="block max-w-70 text-xs break-words text-bad">
                    {void_reason}
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "amount",
            header: "Amount",
            align: "end",
            cell: ({ amount, currency, voided_at }) => (
              <span
                className={voided_at ? "text-muted line-through" : "text-head"}
              >
                <Money amount={amount} currency={currency} />
              </span>
            ),
          },
        ]}
        actions={(payment) => (
          <ActionMenu
            label={`Actions for ${payment.payment_number ?? "this payment"}`}
            items={[
              {
                label: `Open the ${side.noun}`,
                icon: side.icon,
                to: document(payment).to,
              },
              voiding.item({ ...payment, documentId: document(payment).id }),
            ]}
          />
        )}
        empty={empty}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {voiding.dialog}
    </>
  );
}
