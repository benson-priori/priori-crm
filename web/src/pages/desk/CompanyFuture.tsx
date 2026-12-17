import { Plus } from "lucide-react";
import { useState } from "react";

import { useCompanyOutlet } from "@/components/sales-desk/company-outlet";
import { PlannedDialog } from "@/components/sales-desk/PlannedDialog";
import { PlannedTable } from "@/components/sales-desk/PlannedTable";
import { Button } from "@/components/ui/Button";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { FUTURE, type Planned } from "@/services/future";

/** What to take up later with one company. */
export default function CompanyFuture() {
  const { company } = useCompanyOutlet();
  const [adding, setAdding] = useState(false);
  const list = useList<Planned>(FUTURE, { fixed: { companyId: company.id } });
  const add = (
    <Button icon={Plus} onClick={() => setAdding(true)}>
      Plan a deal
    </Button>
  );
  return (
    <>
      {list.items.length > 0 && (
        <div className="mb-3 flex justify-end">{add}</div>
      )}
      <PlannedTable
        list={list}
        ofCompany
        onChanged={list.reload}
        empty={{
          title: "Nothing is planned",
          message: `Plan what to take up later with ${company.name}.`,
          action: add,
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {adding && (
        <PlannedDialog
          company={company}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            list.reload();
          }}
        />
      )}
    </>
  );
}
