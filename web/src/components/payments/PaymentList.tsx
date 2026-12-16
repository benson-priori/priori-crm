import { Ban, ReceiptText } from "lucide-react";
import { useState, type ReactNode } from "react";

import { VoidPaymentDialog } from "@/components/payments/VoidPaymentDialog";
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
import { useList, type List } from "@/hooks/useList";
import { DATE_FILTERS } from "@/lib/filters";
import { methodLabel, PAYMENT_METHODS } from "@/lib/invoices/payments";
import { useOrganisation } from "@/providers/organisation-context";
import type { PaymentRow } from "@/services/invoices";

const PAYMENT_FILTERS = ["state", "currency", "method", ...DATE_FILTERS];

const STATES = [
  { value: "", label: "Received" },
  { value: "voided", label: "Voided" },
];

/**
 * The payments on every invoice, or on one customer's. `above` gets the list,
 * to show figures for the same filters.
 */
export function PaymentList({
  customerId,
  above,
  onChanged,
  action,
  version = 0,
}: {
  customerId?: string | undefined;
  above?: (list: List<PaymentRow>) => ReactNode;
  onChanged?: () => void;
  /** Shown when there are no payments yet. */
  action?: ReactNode;
  /** Raise it to load the list again. */
  version?: number;
}) {
  const { can } = useOrganisation();
  const [voiding, setVoiding] = useState<PaymentRow>();
  const list = useList<PaymentRow>("invoices/payments", {
    filters: PAYMENT_FILTERS,
    ...(customerId && { fixed: { customerId } }),
  });
  const [loaded, setLoaded] = useState(version);
  if (loaded !== version) {
    setLoaded(version);
    list.reload();
  }
  const manager = can({ role: "manager" });

  return (
    <>
      {above?.(list)}
      <ListToolbar
        list={list}
        searchLabel="Search payments"
        tabs={STATES}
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
        rowLink={({ invoice_id }) => `/invoices/${invoice_id}`}
        columns={[
          {
            key: "number",
            header: "Payment",
            cell: (payment) => (
              <span>
                {payment.payment_number ?? "Payment"}{" "}
                {payment.voided_at && <Badge tone="bad">Voided</Badge>}
                <span className="block text-xs font-normal text-muted">
                  for {payment.invoice_reference}
                </span>
              </span>
            ),
          },
          ...(customerId
            ? []
            : [
                {
                  key: "customer",
                  header: "Customer",
                  cell: ({ customer_name }: PaymentRow) => customer_name,
                },
              ]),
          {
            key: "date",
            header: "Received",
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
                label: "Open the invoice",
                icon: ReceiptText,
                to: `/invoices/${payment.invoice_id}`,
              },
              manager &&
                !payment.voided_at && {
                  label: "Void payment",
                  icon: Ban,
                  danger: true,
                  onSelect: () => setVoiding(payment),
                },
            ]}
          />
        )}
        empty={{
          title: "No payments yet",
          message: "Payments recorded on invoices show here.",
          action,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {voiding && (
        <VoidPaymentDialog
          payment={{ ...voiding, invoiceId: voiding.invoice_id }}
          onClose={() => setVoiding(undefined)}
          onVoided={() => {
            setVoiding(undefined);
            list.reload();
            onChanged?.();
          }}
        />
      )}
    </>
  );
}
