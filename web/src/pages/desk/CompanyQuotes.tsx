import { useCompanyOutlet } from "@/components/sales-desk/company-outlet";
import { SalesQuoteTable } from "@/components/sales-desk/SalesQuoteTable";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { useSalesQuoteActions } from "@/hooks/useSalesQuoteActions";
import { SALES_QUOTES, type SalesQuoteRow } from "@/services/sales-quotes";

/** A company's quotes, in every currency. */
export default function CompanyQuotes() {
  const { company, reload } = useCompanyOutlet();
  const list = useList<SalesQuoteRow>(SALES_QUOTES, {
    fixed: { companyId: company.id },
  });
  const { items, dialogs } = useSalesQuoteActions({
    onChanged: () => {
      list.reload();
      reload();
    },
  });
  return (
    <>
      <SalesQuoteTable
        list={list}
        items={items}
        ofCompany
        empty={{
          title: "No quotes yet",
          message: "Write one from the page of a deal.",
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} />
      {dialogs}
    </>
  );
}
