import { Link } from "react-router-dom";

import { ActivityList } from "@/components/sales-desk/ActivityList";
import { useCompanyOutlet } from "@/components/sales-desk/company-outlet";
import { ListStates } from "@/components/ui/DataTable";
import { Card } from "@/components/ui/Page";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { usePageLink } from "@/hooks/usePageLink";
import { SECTIONS } from "@/lib/sections";
import type { CompanyActivity as Activity } from "@/services/companies";

/** What happened on all of a company's deals. */
export default function CompanyActivity() {
  const { company } = useCompanyOutlet();
  const link = usePageLink();
  const list = useList<Activity>("sales-desk/activities", {
    fixed: { companyId: company.id },
  });
  const about = ({ deal_id, deal_name }: Activity) => {
    const deal = link(SECTIONS.pipeline, undefined, `/${deal_id}`);
    return deal ? (
      <Link to={deal} className="text-accent hover:underline">
        {deal_name}
      </Link>
    ) : (
      deal_name
    );
  };
  return (
    <>
      <ListStates
        list={list}
        empty={{
          title: "No activity yet",
          message: "Calls, emails and notes on this company's deals show here.",
        }}
      >
        {(activities) => (
          <Card>
            <ActivityList activities={activities} about={about} />
          </Card>
        )}
      </ListStates>
      <Pagination metadata={list.metadata} onPage={list.setPage} />
    </>
  );
}
