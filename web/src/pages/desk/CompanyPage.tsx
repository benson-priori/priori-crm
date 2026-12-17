import { Link, Outlet, useParams } from "react-router-dom";

import type { CompanyOutlet } from "@/components/sales-desk/company-outlet";
import { InfoStrip } from "@/components/sales-desk/InfoStrip";
import { StatusBadge } from "@/components/ui/Badge";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { ActionMenu } from "@/components/ui/Menu";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { Tabs } from "@/components/ui/Tabs";
import { useCompanyActions } from "@/hooks/useCompanyActions";
import { usePageLink } from "@/hooks/usePageLink";
import { useResource } from "@/hooks/useResource";
import { plural } from "@/lib/formats";
import { COMPANY_TABS } from "@/lib/sales-desk/company-tabs";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";
import { getCompany, type CompanyDetail } from "@/services/companies";

export default function CompanyPage() {
  const { id = "" } = useParams();
  const loaded = useResource(`sales-desk/companies/${id}`, (signal) =>
    getCompany(id, signal)
  );
  return (
    <ResourceView resource={loaded}>
      {(company) => <CompanyRecord company={company} reload={loaded.reload} />}
    </ResourceView>
  );
}

const totals = (entries: CompanyDetail["won"]) => ({
  value: (
    <MoneyList
      amounts={entries.map(({ currency, value }) => ({
        currency,
        amount: value,
      }))}
    />
  ),
  note:
    entries.length > 0 &&
    plural(
      entries.reduce((count, { deal_count }) => count + deal_count, 0),
      "deal"
    ),
});

/** The top of a company's page. The open tab is below it. */
function CompanyRecord({ company, reload }: CompanyOutlet) {
  const { can } = useOrganisation();
  const link = usePageLink();
  const { items, dialogs } = useCompanyActions({ onChanged: reload });
  const { customer } = company;
  const customerPage =
    customer && link(SECTIONS.customers, undefined, `/${customer.id}`);
  const awaiting = company.quotes_awaiting_reply;

  return (
    <>
      <PageHeader
        title={company.name}
        badge={<StatusBadge kind="company" status={company.status} />}
        description={[company.industry, company.city, company.currency]
          .filter(Boolean)
          .join(" · ")}
        actions={
          <ActionMenu
            size="md"
            label={`Actions for ${company.name}`}
            items={items(company)}
          />
        }
      />
      <InfoStrip
        label="Details"
        facts={[
          { label: "Contact", value: company.contact },
          {
            label: "Email",
            value: company.email && (
              <a
                href={`mailto:${company.email}`}
                className="break-all text-accent hover:underline"
              >
                {company.email}
              </a>
            ),
          },
          { label: "Phone", value: company.phone },
          {
            label: "Microsoft 365 tenant",
            value: company.tenant_domain && (
              <span className="break-all">{company.tenant_domain}</span>
            ),
          },
          { label: "Owner", value: company.owner?.name },
          {
            label: "Business Central",
            value: customer ? (
              customerPage ? (
                <Link to={customerPage} className="text-accent hover:underline">
                  {customer.customer_code ?? customer.name}
                </Link>
              ) : (
                (customer.customer_code ?? customer.name)
              )
            ) : (
              <span className="text-muted">Not a customer yet</span>
            ),
          },
        ]}
      />
      <FigureStrip
        label="Deals and quotes"
        figures={[
          { label: "Open pipeline", ...totals(company.open_pipeline) },
          { label: "Won", ...totals(company.won) },
          {
            label: "Quotes",
            value: company.quote_count,
            note: awaiting > 0 && `${awaiting} waiting for an answer`,
          },
        ]}
      />
      <div className="mb-4">
        <Tabs
          label={company.name}
          tabs={COMPANY_TABS.filter(({ section }) => can(section)).map(
            ({ path, label }) => ({
              to: `/desk/companies/${company.id}/${path}`,
              label,
            })
          )}
        />
      </div>
      <Outlet context={{ company, reload } satisfies CompanyOutlet} />
      {dialogs}
    </>
  );
}
