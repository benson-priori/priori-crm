import { Plus } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { useCompanyOutlet } from "@/components/sales-desk/company-outlet";
import { StartOnboardingDialog } from "@/components/sales-desk/OnboardingDialogs";
import { OnboardingTable } from "@/components/sales-desk/OnboardingTable";
import { Button } from "@/components/ui/Button";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { SECTIONS } from "@/lib/sections";
import { ONBOARDINGS, type Onboarding } from "@/services/onboarding";

export default function CompanyOnboarding() {
  const { company } = useCompanyOutlet();
  const navigate = useNavigate();
  const [starting, setStarting] = useState(false);
  const list = useList<Onboarding>(ONBOARDINGS, {
    fixed: { companyId: company.id, tab: "all" },
  });
  return (
    <>
      <OnboardingTable
        list={list}
        ofCompany
        empty={{
          title: "No onboarding yet",
          message: "It starts when a deal is won, or you can start it here.",
          action: (
            <Button icon={Plus} onClick={() => setStarting(true)}>
              Start onboarding
            </Button>
          ),
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {starting && (
        <StartOnboardingDialog
          company={company}
          onClose={() => setStarting(false)}
          onSaved={({ id }) =>
            void navigate(`${SECTIONS.onboarding.path}/${id}`)
          }
        />
      )}
    </>
  );
}
