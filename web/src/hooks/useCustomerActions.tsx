import {
  ChartNoAxesColumn,
  FileText,
  Pencil,
  ReceiptText,
  Trash2,
  UserCheck,
  UserX,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import {
  customerStatementPage,
  customerStatementPath,
} from "@/components/customers/customer-statement";
import { DeleteCustomerDialog } from "@/components/customers/DeleteCustomerDialog";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { useStatementActions } from "@/hooks/useStatementActions";
import { pageAt } from "@/lib/query";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { activateCustomer, deactivateCustomer } from "@/services/customers";

export interface ActionCustomer {
  id: string;
  name: string;
  status: string;
  /** They owe something, in any currency. */
  owes: boolean;
  /** The report of them opens in it. */
  currency?: string | undefined;
}

/**
 * Everything that can be done to a customer, for their row in the list and
 * for their own page. Render `dialogs` once on the page.
 */
export function useCustomerActions({
  onChanged,
  onDeleted = onChanged,
}: {
  onChanged: () => void;
  onDeleted?: () => void;
}) {
  const { can } = useOrganisation();
  const confirm = useConfirm();
  const { busy, act, actOnAll } = useAction();
  const statements = useStatementActions();
  const [deleting, setDeleting] = useState<ActionCustomer>();

  const activate = async ({ id, name }: ActionCustomer) => {
    const done = await act(
      id,
      () => activateCustomer(id),
      `${name} is active.`
    );
    if (done) onChanged();
  };

  const deactivate = async ({ id, name, owes }: ActionCustomer) => {
    const yes = await confirm({
      title: `Deactivate ${name}?`,
      body: `They cannot be put on new quotes and invoices until you activate them again.${owes ? " They still owe you money, and that stays." : ""}`,
      confirmLabel: "Deactivate",
    });
    if (!yes) return;
    const done = await act(
      id,
      () => deactivateCustomer(id, owes),
      `${name} is inactive.`
    );
    if (done) onChanged();
  };

  const items = (customer: ActionCustomer): MenuItems => {
    const { id, name, status, currency } = customer;
    if (status === "deleted") return [];
    const active = status === "active";
    return [
      active &&
        can(SECTIONS.quotes) && {
          label: "New quote",
          icon: FileText,
          to: `/quotes/new?customer=${id}`,
        },
      active &&
        can(SECTIONS.invoices) && {
          label: "New invoice",
          icon: ReceiptText,
          to: `/invoices/new?customer=${id}`,
        },
      ...(can(SECTIONS.invoices)
        ? [
            active && { separator: true as const },
            ...statements.items(customerStatementPage(id), {
              path: customerStatementPath(id),
              name,
              canEmail: true,
            }),
            can(SECTIONS.salesReport) && {
              label: "Sales report",
              icon: ChartNoAxesColumn,
              to: pageAt(SECTIONS.salesReport.path, {
                customerId: id,
                currency,
              }),
            },
            { separator: true as const },
          ]
        : []),
      { label: "Edit", icon: Pencil, to: `/customers/${id}/edit` },
      active
        ? {
            label: "Deactivate",
            icon: UserX,
            onSelect: () => void deactivate(customer),
          }
        : {
            label: "Activate",
            icon: UserCheck,
            onSelect: () => void activate(customer),
          },
      { separator: true },
      {
        label: "Delete",
        icon: Trash2,
        danger: true,
        onSelect: () => setDeleting(customer),
      },
    ];
  };

  const dialogs: ReactNode = (
    <>
      {statements.dialogs}
      {deleting && (
        <DeleteCustomerDialog
          customer={deleting}
          onClose={() => setDeleting(undefined)}
          onDeleted={() => {
            setDeleting(undefined);
            onDeleted();
          }}
        />
      )}
    </>
  );

  return { busy, items, dialogs, actOnAll };
}
