import {
  ChartNoAxesColumn,
  HandCoins,
  Package,
  Pencil,
  Receipt,
  Trash2,
  UserCheck,
  UserX,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import { ExpenseDialog } from "@/components/expenses/ExpenseDialog";
import { PaymentDialog } from "@/components/payments/PaymentDialog";
import { PAID } from "@/components/payments/sides";
import type { MenuItems } from "@/components/ui/Menu";
import {
  vendorStatementPage,
  vendorStatementPath,
} from "@/components/vendors/vendor-statement";
import { useAction } from "@/hooks/useAction";
import { useStatementActions } from "@/hooks/useStatementActions";
import { pageAt } from "@/lib/query";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  activateVendor,
  deactivateVendor,
  deleteVendor,
  getVendor,
  type Vendor,
} from "@/services/vendors";

export interface ActionVendor {
  id: string;
  name: string;
  active: boolean;
  /** Something is owed to them, in any currency. */
  owed: boolean;
  /** The report of them opens in it. */
  currency?: string | undefined;
}

/**
 * Everything that can be done to a vendor, for their row in the list and for
 * their own page. Render `dialogs` once on the page.
 */
export function useVendorActions({
  onChanged,
  onDeleted = onChanged,
}: {
  onChanged: () => void;
  onDeleted?: () => void;
}) {
  const { can } = useOrganisation();
  const manager = can({ role: "manager" });
  const expenses = can(SECTIONS.expenses);
  const confirm = useConfirm();
  const { busy, act } = useAction();
  const statements = useStatementActions();
  const [paying, setPaying] = useState<ActionVendor>();
  const [billing, setBilling] = useState<Vendor>();

  /** A row in the list does not have the terms an expense starts with. */
  const addExpense = async ({ id }: ActionVendor) => {
    const loaded = await act(id, () => getVendor(id), "");
    if (loaded) setBilling(loaded.answer);
  };

  const activate = async ({ id, name }: ActionVendor) => {
    if (await act(id, () => activateVendor(id), `${name} is active.`))
      onChanged();
  };

  const deactivate = async ({ id, name, owed }: ActionVendor) => {
    const yes = await confirm({
      title: `Deactivate ${name}?`,
      body: `They cannot be put on new orders and expenses until you activate them again.${owed ? " You still owe them money, and that stays." : ""}`,
      confirmLabel: "Deactivate",
    });
    if (!yes) return;
    if (await act(id, () => deactivateVendor(id), `${name} is inactive.`))
      onChanged();
  };

  const remove = async ({ id, name }: ActionVendor) => {
    const yes = await confirm({
      title: `Delete ${name}?`,
      body: "This cannot be undone. A vendor with an order or an expense cannot be deleted; deactivate them instead.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!yes) return;
    if (await act(id, () => deleteVendor(id), `${name} is deleted.`))
      onDeleted();
  };

  const items = (vendor: ActionVendor): MenuItems => {
    const { id, name, active, owed, currency } = vendor;
    return [
      active &&
        can(SECTIONS.purchaseOrders) && {
          label: "New purchase order",
          icon: Package,
          to: `/purchase-orders/new?vendor=${id}`,
        },
      active &&
        expenses && {
          label: "Add expense",
          icon: Receipt,
          onSelect: () => void addExpense(vendor),
        },
      expenses &&
        manager &&
        owed && {
          label: "Record payment",
          icon: HandCoins,
          onSelect: () => setPaying(vendor),
        },
      { separator: true },
      ...statements.items(vendorStatementPage(id), {
        path: vendorStatementPath(id),
        name,
        canEmail: manager,
      }),
      can(SECTIONS.purchasesReport) && {
        label: "Purchases report",
        icon: ChartNoAxesColumn,
        to: pageAt(SECTIONS.purchasesReport.path, { vendorId: id, currency }),
      },
      { separator: true },
      { label: "Edit", icon: Pencil, to: `/vendors/${id}/edit` },
      active
        ? {
            label: "Deactivate",
            icon: UserX,
            onSelect: () => void deactivate(vendor),
          }
        : {
            label: "Activate",
            icon: UserCheck,
            onSelect: () => void activate(vendor),
          },
      manager && { separator: true },
      manager && {
        label: "Delete",
        icon: Trash2,
        danger: true,
        onSelect: () => void remove(vendor),
      },
    ];
  };

  const dialogs: ReactNode = (
    <>
      {statements.dialogs}
      {billing && (
        <ExpenseDialog
          vendor={billing}
          onClose={() => setBilling(undefined)}
          onSaved={() => {
            setBilling(undefined);
            onChanged();
          }}
        />
      )}
      {paying && (
        <PaymentDialog
          side={PAID}
          partyId={paying.id}
          onClose={() => setPaying(undefined)}
          onSaved={() => {
            setPaying(undefined);
            onChanged();
          }}
        />
      )}
    </>
  );

  return {
    busy,
    items,
    dialogs,
    pay: setPaying,
    addExpense: (vendor: ActionVendor) => void addExpense(vendor),
  };
}
