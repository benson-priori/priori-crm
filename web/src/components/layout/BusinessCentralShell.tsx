import { Shell } from "@/components/layout/Shell";
import { BUSINESS_CENTRAL_NAV } from "@/lib/sections";

export default function BusinessCentralShell() {
  return <Shell area="Business Central" groups={BUSINESS_CENTRAL_NAV} />;
}
