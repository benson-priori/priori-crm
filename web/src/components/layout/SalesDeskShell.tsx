import { Shell } from "@/components/layout/Shell";
import { HOME, SALES_DESK_NAV, SECTIONS } from "@/lib/sections";

export default function SalesDeskShell() {
  return (
    <Shell
      area={SECTIONS.salesDesk.label}
      groups={SALES_DESK_NAV}
      back={{ to: HOME, label: "Back to Business Central" }}
      wide
    />
  );
}
