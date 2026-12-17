import { Link2, Link2Off, Pencil, UserRound } from "lucide-react";
import { useState, type ReactNode } from "react";

import { CompanyDialog } from "@/components/sales-desk/CompanyDialog";
import { LinkCustomerDialog } from "@/components/sales-desk/LinkCustomerDialog";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { usePageLink } from "@/hooks/usePageLink";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  getCompany,
  linkCustomer,
  type Company,
  type CompanyDetail,
} from "@/services/companies";

/**
 * What can be done to a company, for its row in the list and for its own
 * page. Render `dialogs` once on the page.
 */
export function useCompanyActions({ onChanged }: { onChanged: () => void }) {
  const { can } = useOrganisation();
  const confirm = useConfirm();
  const link = usePageLink();
  const { busy, act } = useAction();
  const [open, setOpen] = useState<{
    what: "edit" | "link";
    company: CompanyDetail;
  }>();

  /** A row does not say whether its currency is fixed, so load it first. */
  const start = async (what: "edit" | "link", { id }: Company) => {
    const found = await act(id, () => getCompany(id), "");
    if (found) setOpen({ what, company: found.answer });
  };

  const unlink = async ({ id, name, customer }: Company) => {
    const yes = await confirm({
      title: `Unlink ${name}?`,
      body: `${customer?.name ?? "The customer"} stays in Business Central. Syncing the next quote of ${name} adds a new customer, unless you link one first.`,
      confirmLabel: "Unlink",
    });
    if (!yes) return;
    const done = await act(
      id,
      () => linkCustomer(id, null),
      `${name} is no longer linked.`
    );
    if (done) onChanged();
  };

  const items = (company: Company): MenuItems => {
    const { customer } = company;
    // The first link is for anyone. Changing one moves where quotes are billed.
    const links =
      can(SECTIONS.customers) && (!customer || can({ role: "manager" }));
    const customerPage =
      customer && link(SECTIONS.customers, undefined, `/${customer.id}`);
    return [
      {
        label: "Edit",
        icon: Pencil,
        onSelect: () => void start("edit", company),
      },
      (links || Boolean(customerPage)) && { separator: true },
      customerPage
        ? {
            label: "Open in Business Central",
            icon: UserRound,
            to: customerPage,
          }
        : null,
      links && {
        label: customer ? "Change the customer" : "Link to a customer",
        icon: Link2,
        onSelect: () => void start("link", company),
      },
      links &&
        customer && {
          label: "Unlink the customer",
          icon: Link2Off,
          onSelect: () => void unlink(company),
        },
    ];
  };

  const close = () => setOpen(undefined);
  const saved = () => {
    close();
    onChanged();
  };
  const dialogs: ReactNode =
    open &&
    (open.what === "edit" ? (
      <CompanyDialog company={open.company} onClose={close} onSaved={saved} />
    ) : (
      <LinkCustomerDialog
        company={open.company}
        onClose={close}
        onLinked={saved}
      />
    ));

  return { busy, items, dialogs };
}
