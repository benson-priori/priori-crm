import { Download, FileSpreadsheet, ScrollText } from "lucide-react";

import type { StatementSource } from "@/components/statements/source";
import { NotReconciled } from "@/components/statements/StatementView";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Facts } from "@/components/ui/Facts";
import { DateText, Money } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { useStatementActions } from "@/hooks/useStatementActions";
import type { StatementAccount } from "@/lib/statements/account";

/** The last 12 months in four figures per currency, with a way to the rest. */
export function StatementSummary({ source }: { source: StatementSource }) {
  const { path, page, load } = source;
  const loaded = useResource(`${path}/summary`, (signal) =>
    load({ path }, signal)
  );
  const { busy, pdf, excel } = useStatementActions();
  return (
    <Card
      title="Statement"
      description={
        loaded.data && (
          <>
            <DateText value={loaded.data.from} /> to{" "}
            <DateText value={loaded.data.to} />
          </>
        )
      }
    >
      <ResourceView resource={loaded}>
        {({ accounts }) => (
          <>
            <div className="flex flex-col gap-4">
              {accounts.map((account) => (
                <Summary
                  key={account.currency}
                  account={account}
                  source={source}
                />
              ))}
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <ButtonLink size="sm" variant="soft" icon={ScrollText} to={page}>
                View statement
              </ButtonLink>
              <Button
                size="sm"
                icon={Download}
                pending={busy === "pdf"}
                onClick={() => pdf({ path })}
              >
                PDF
              </Button>
              <Button
                size="sm"
                icon={FileSpreadsheet}
                pending={busy === "excel"}
                onClick={() => excel({ path })}
              >
                Excel
              </Button>
            </div>
          </>
        )}
      </ResourceView>
    </Card>
  );
}

function Summary({
  account,
  source,
}: {
  account: StatementAccount;
  source: StatementSource;
}) {
  const { currency, opening, charged, paid, closing, reconciled } = account;
  const { words } = source;
  const figures = [
    { label: "Opening balance", amount: opening },
    { label: words.charged, amount: charged },
    { label: "Paid", amount: paid },
    { label: words.closing, amount: closing, strong: true },
  ];
  return (
    <section
      aria-label={`Account in ${currency}`}
      className="border-line not-first:border-t not-first:pt-4"
    >
      {!reconciled && <NotReconciled account={account} source={source} />}
      <Facts
        facts={figures.map(({ label, amount, strong = false }) => ({
          label,
          value: (
            <Money
              amount={amount}
              currency={currency}
              className={strong ? "font-semibold" : ""}
            />
          ),
        }))}
      />
    </section>
  );
}
