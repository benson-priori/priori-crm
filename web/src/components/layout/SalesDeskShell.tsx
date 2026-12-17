import { Plus } from "lucide-react";
import { useLocation } from "react-router-dom";

import { Shell } from "@/components/layout/Shell";
import { buttonClass } from "@/components/ui/button-class";
import { Menu, type MenuItems } from "@/components/ui/Menu";
import { ADD } from "@/hooks/useOpenParam";
import { useKept } from "@/hooks/useKept";
import { useResource } from "@/hooks/useResource";
import {
  HOME,
  SALES_DESK_NAV,
  SECTIONS,
  type SectionKey,
} from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import { getNotifications } from "@/services/sales-desk";

export default function SalesDeskShell() {
  const { pathname } = useLocation();
  // The numbers follow what is done on the pages. Nobody needs to see one fail.
  const loaded = useResource(
    `sales-desk/notifications, seen from ${pathname}`,
    getNotifications
  );
  const data = useKept(loaded.data, "sales-desk/notifications");

  return (
    <Shell
      area={SECTIONS.salesDesk.label}
      groups={SALES_DESK_NAV}
      back={{ to: HOME, label: "Back to Business Central" }}
      wide
      actions={<NewMenu />}
      badges={
        data && {
          pipeline: {
            count: data.stale_deals,
            says: "without activity lately",
          },
          companies: {
            count: data.companies_unsynced,
            says: "with billing details to check",
          },
          future: { count: data.future_pipeline_due, says: "to take up now" },
        }
      }
    />
  );
}

const NEW: readonly {
  section: SectionKey;
  label: string;
  /** Another section it cannot do without. */
  needs?: SectionKey;
}[] = [
  { section: "pipeline", label: "Deal" },
  { section: "deskQuotes", label: "Quote", needs: "products" },
  { section: "companies", label: "Company" },
  { section: "future", label: "Planned deal" },
  { section: "onboarding", label: "Onboarding" },
];

/** Adds something from any page. The page it belongs to opens the form. */
function NewMenu() {
  const { can } = useOrganisation();
  const items: MenuItems = [
    ...NEW.map(
      ({ section, label, needs }) =>
        can(SECTIONS[section]) &&
        (!needs || can(SECTIONS[needs])) && {
          label,
          icon: SECTIONS[section].icon,
          to: `${SECTIONS[section].path}?${ADD}=1`,
        }
    ),
    can({ ...SECTIONS.products, role: "manager" }) && {
      label: "Product",
      icon: SECTIONS.products.icon,
      to: `${SECTIONS.products.path}?${ADD}=1`,
    },
  ];
  return (
    <Menu
      label="Add something"
      items={items}
      align="end"
      className={buttonClass({ size: "sm" })}
    >
      <Plus size={14} aria-hidden />
      New
    </Menu>
  );
}
