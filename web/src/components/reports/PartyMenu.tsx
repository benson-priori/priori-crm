import { ScrollText, User } from "lucide-react";

import { ActionMenu } from "@/components/ui/Menu";
import { usePageLink } from "@/hooks/usePageLink";
import { SECTIONS } from "@/lib/sections";

/** From a row of a report to the customer or vendor it is about. */
export function PartyMenu({
  side,
  id,
  name,
}: {
  side: "customer" | "vendor";
  id: string;
  name: string;
}) {
  const link = usePageLink();
  const page = link(SECTIONS[`${side}s`], undefined, `/${id}`);
  if (!page) return null;
  // A customer's statement is offered with the invoices.
  const statement = side === "vendor" || Boolean(link(SECTIONS.invoices));
  return (
    <ActionMenu
      label={`Actions for ${name}`}
      items={[
        { label: `Open the ${side}`, icon: User, to: page },
        statement && {
          label: "View statement",
          icon: ScrollText,
          to: `${page}/statement`,
        },
      ]}
    />
  );
}
