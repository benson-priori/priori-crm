import { Plus } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { useCompanyOutlet } from "@/components/sales-desk/company-outlet";
import { DealDialog } from "@/components/sales-desk/DealDialog";
import { DealTable } from "@/components/sales-desk/DealTable";
import { Button } from "@/components/ui/Button";
import { Pagination } from "@/components/ui/Pagination";
import { useDealActions } from "@/hooks/useDealActions";
import { useList } from "@/hooks/useList";
import { SECTIONS } from "@/lib/sections";
import type { DealRow } from "@/services/deals";

const page = (id: string) => `${SECTIONS.pipeline.path}/${id}`;

/** A company's deals, in every currency. */
export default function CompanyDeals() {
  const { company, reload } = useCompanyOutlet();
  const navigate = useNavigate();
  const [adding, setAdding] = useState(false);
  const list = useList<DealRow>("deals", {
    fixed: { companyId: company.id, tab: "all" },
  });
  const actions = useDealActions({
    onChanged: () => {
      list.reload();
      reload();
    },
  });
  const add = (
    <Button icon={Plus} onClick={() => setAdding(true)}>
      Add deal
    </Button>
  );
  return (
    <>
      {list.items.length > 0 && (
        <div className="mb-3 flex justify-end">{add}</div>
      )}
      <DealTable
        list={list}
        actions={actions}
        open={page}
        ofCompany
        empty={{
          title: "No deals yet",
          message: `Add what you are selling to ${company.name}.`,
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {actions.dialogs}
      {adding && (
        <DealDialog
          company={company}
          onClose={() => setAdding(false)}
          onSaved={({ id }) => void navigate(page(id))}
        />
      )}
    </>
  );
}
