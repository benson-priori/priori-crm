import { Link } from "react-router-dom";

import { Button } from "@/components/ui/Button";
import { useAction } from "@/hooks/useAction";
import { useResource } from "@/hooks/useResource";
import { SECTIONS } from "@/lib/sections";
import { createCompany, getCompanyOfCustomer } from "@/services/companies";

/** The company a customer is on the Sales Desk, or a way to add it there. */
export function SalesDeskCompany({
  customer: { id, status },
}: {
  customer: { id: string; status: string };
}) {
  const company = useResource(`sales-desk/companies?customer=${id}`, (signal) =>
    getCompanyOfCustomer(id, signal)
  );
  const { busy, act } = useAction();
  if (company.data) {
    return (
      <Link
        to={`${SECTIONS.companies.path}/${company.data.id}`}
        className="text-accent hover:underline"
      >
        {company.data.name}
      </Link>
    );
  }
  if (company.data === undefined || status !== "active") return "—";

  const add = async () => {
    const done = await act(
      id,
      () => createCompany({ customerId: id }),
      ({ name }) => `${name} is on the Sales Desk.`
    );
    if (done) company.setData(done.answer);
  };
  return (
    <Button size="sm" pending={Boolean(busy)} onClick={() => void add()}>
      Add to the Sales Desk
    </Button>
  );
}
