import { HandCoins, Pencil } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { AttachmentsCard } from "@/components/documents/AttachmentsCard";
import { DocumentView, Timeline } from "@/components/documents/DocumentView";
import { ExchangeRateCard } from "@/components/documents/ExchangeRateCard";
import { PartyCard } from "@/components/documents/PartyCard";
import { PaymentsCard } from "@/components/payments/PaymentsCard";
import { PAID } from "@/components/payments/sides";
import { StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Facts, FigureStrip } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card, PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { vendorStatementPage } from "@/components/vendors/vendor-statement";
import { useExpenseActions } from "@/hooks/useExpenseActions";
import { useResource } from "@/hooks/useResource";
import { isNegative, subtractAmounts } from "@/lib/numbers";
import { SECTIONS } from "@/lib/sections";
import type { StatusOf } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import {
  EXPENSE_FILE_MEGABYTES,
  getExpense,
  setExpenseRate,
  type Expense,
} from "@/services/expenses";

export default function ExpensePage() {
  const { id = "" } = useParams();
  const expense = useResource(`expenses/${id}`, (signal) =>
    getExpense(id, signal)
  );
  return (
    <ResourceView resource={expense}>
      {(data) => <ExpenseRecord expense={data} onChanged={expense.reload} />}
    </ResourceView>
  );
}

function ExpenseRecord({
  expense,
  onChanged,
}: {
  expense: Expense;
  onChanged: () => void;
}) {
  const { can } = useOrganisation();
  const actions = useExpenseActions({ onChanged });
  const { busy, items, dialogs } = actions;
  const { currency, vendor, status, balance_due: balance } = expense;
  const allows = actions.allows(expense);
  const live = status !== "canceled";
  const settled = status === "paid";

  return (
    <>
      <PageHeader
        title={expense.expense_reference}
        badge={
          <StatusBadge kind="expense" status={status as StatusOf<"expense">} />
        }
        description={expense.description}
        actions={
          <>
            {allows.edit && (
              <Button icon={Pencil} onClick={() => actions.edit(expense)}>
                Edit
              </Button>
            )}
            {allows.pay && (
              <Button
                icon={HandCoins}
                variant="primary"
                onClick={() => actions.pay(expense)}
              >
                Record payment
              </Button>
            )}
            <ActionMenu
              size="md"
              label={`Actions for ${expense.expense_reference}`}
              items={items(expense)}
            />
          </>
        }
      />
      <div aria-busy={Boolean(busy)}>
        <FigureStrip
          label="Amounts"
          figures={[
            {
              label: "Total",
              value: <Money amount={expense.total_due} currency={currency} />,
            },
            {
              label: "Paid",
              value: <Money amount={expense.amount_paid} currency={currency} />,
            },
            isNegative(balance)
              ? {
                  label: "Vendor credit",
                  value: (
                    <Money
                      amount={subtractAmounts("0", balance)}
                      currency={currency}
                    />
                  ),
                  note: "Paid above the total",
                  tone: "ok",
                }
              : {
                  label: "You owe",
                  value: live ? (
                    <Money amount={balance} currency={currency} />
                  ) : (
                    "—"
                  ),
                  tone: status === "overdue" ? "bad" : undefined,
                },
            {
              label: "Due",
              value: <DateText value={expense.due_date} />,
              note: live && !settled && <DueText date={expense.due_date} />,
            },
          ]}
        />
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
          <DocumentView
            document={expense}
            details={
              <Facts
                facts={[
                  {
                    label: "Expense date",
                    value: <DateText value={expense.expense_date} />,
                  },
                  { label: "Category", value: expense.category },
                  { label: "Currency", value: currency },
                  {
                    label: "Vendor’s invoice number",
                    value: expense.vendor_reference,
                  },
                  {
                    label: "Purchase order",
                    value:
                      expense.purchase_order_id &&
                      (can(SECTIONS.purchaseOrders) ? (
                        <Link
                          to={`/purchase-orders/${expense.purchase_order_id}`}
                          className="text-accent hover:underline"
                        >
                          {expense.po_reference}
                        </Link>
                      ) : (
                        expense.po_reference
                      )),
                  },
                ]}
              />
            }
          />
          <div className="flex min-w-0 flex-col gap-4">
            {(live || Boolean(expense.voided_payments?.length)) && (
              <PaymentsCard
                side={PAID}
                document={expense}
                onAdd={allows.pay ? () => actions.pay(expense) : undefined}
                onChanged={onChanged}
              />
            )}
            <PartyCard
              title="Vendor"
              {...(can(SECTIONS.vendors) && {
                to: `/vendors/${vendor.id}`,
                statement: vendorStatementPage(vendor.id),
              })}
              name={vendor.vendor_name}
              email={vendor.email}
              phone={vendor.phone_primary}
              square
            />
            <AttachmentsCard
              to={`expenses/${expense.id}`}
              files={expense.documents ?? []}
              maxMegabytes={EXPENSE_FILE_MEGABYTES}
              onChanged={onChanged}
            />
            {currency !== "KES" && (
              <ExchangeRateCard
                document={{
                  ...expense,
                  noun: "expense",
                  reference: expense.expense_reference,
                  save: (rate) => setExpenseRate(expense, rate),
                }}
                onChanged={onChanged}
              />
            )}
            <Card title="History">
              <Timeline
                events={[
                  { label: "Added", at: expense.created_at },
                  { label: "Paid", at: expense.paid_at },
                  { label: "Cancelled", at: expense.canceled_at },
                ]}
              />
            </Card>
          </div>
        </div>
      </div>
      {dialogs}
    </>
  );
}
