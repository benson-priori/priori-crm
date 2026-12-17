import { Download, FileSpreadsheet, Mail, Printer } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import type { StatementSource } from "@/components/statements/source";
import { StatementView } from "@/components/statements/StatementView";
import { Button } from "@/components/ui/Button";
import { Field } from "@/components/ui/Field";
import { DateText } from "@/components/ui/Figures";
import { Input, Options, Select } from "@/components/ui/Inputs";
import { FormError, ResourceView } from "@/components/ui/States";
import { useKept } from "@/hooks/useKept";
import { useResource } from "@/hooks/useResource";
import {
  useStatementActions,
  type ActionStatement,
} from "@/hooks/useStatementActions";
import {
  choiceProblem,
  choiceQuery,
  RANGES,
  readChoice,
  writeChoice,
  type StatementChoice,
  type StatementRange,
} from "@/lib/statements/choice";
import { useOrganisation } from "@/providers/organisation-context";

/**
 * A statement with its period and currency to choose, and what to do with
 * it. The PDF, the Excel file and the email are always of what is shown.
 */
export function StatementPanel({ source }: { source: StatementSource }) {
  const { path, name, currencies, oneAtATime, load, canEmail } = source;
  const { context } = useOrganisation();
  const today = context.reportingDate;
  const [address, setAddress] = useSearchParams();
  const choice = readChoice(address, currencies);
  const problem = choiceProblem(choice, today);
  const query = choiceQuery(choice);

  const loaded = useResource(
    problem ? null : `${path}?${JSON.stringify(query)}`,
    (signal) => load({ path, query }, signal)
  );
  const statement = loaded.data;
  const shown = useKept(statement, path);

  const choose = (changes: Partial<StatementChoice>) =>
    setAddress(writeChoice({ ...choice, ...changes }), { replace: true });
  // The dates of the period in use, to start from when one is changed.
  const custom = choice.range === "custom";
  const from = custom ? choice.from : (shown?.from ?? "");
  const to = custom ? choice.to : (shown?.to ?? "");

  const target = statement && {
    path,
    name,
    canEmail,
    // The very dates on the screen, even if the day changes meanwhile.
    query: {
      period_start: statement.from,
      period_end: statement.to,
      currency: choice.currency,
    },
    warning: statement.accounts.every(({ reconciled }) => reconciled)
      ? undefined
      : "This statement does not add up. Read the warning on it before you send it.",
  };

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-3.5 rounded-card bg-surface px-5 py-4 shadow-card">
        <div className="grid grid-cols-2 gap-3 max-sm:w-full sm:flex sm:flex-wrap">
          <Field label="Period" className="max-sm:col-span-2 sm:w-47">
            {(control) => (
              <Select
                {...control}
                value={choice.range}
                onChange={({ target: { value } }) =>
                  choose({ range: value as StatementRange, from, to })
                }
              >
                <Options options={RANGES} />
              </Select>
            )}
          </Field>
          <Field label="From">
            {(control) => (
              <Input
                {...control}
                type="date"
                value={from}
                max={to || today}
                onChange={({ target: { value } }) =>
                  choose({ range: "custom", from: value, to })
                }
              />
            )}
          </Field>
          <Field label="To">
            {(control) => (
              <Input
                {...control}
                type="date"
                value={to}
                min={from || undefined}
                max={today}
                onChange={({ target: { value } }) =>
                  choose({ range: "custom", from, to: value })
                }
              />
            )}
          </Field>
          {currencies.length > 1 && (
            <Field label="Currency" className="max-sm:col-span-2 sm:w-38">
              {(control) => (
                <Select
                  {...control}
                  value={choice.currency || (oneAtATime ? currencies[0] : "")}
                  onChange={({ target: { value } }) =>
                    choose({ currency: value })
                  }
                >
                  {!oneAtATime && <option value="">All currencies</option>}
                  <Options
                    options={currencies.map((code) => ({
                      value: code,
                      label: code,
                    }))}
                  />
                </Select>
              )}
            </Field>
          )}
        </div>
        <Actions target={target} canEmail={canEmail} />
      </div>
      {problem && (
        <div className="mb-4">
          <FormError message={problem} />
        </div>
      )}
      {shown && !loaded.error ? (
        <>
          <p className="mb-3 flex flex-wrap gap-x-2 text-sm text-muted">
            <span className="font-medium text-head">{shown.number}</span>
            <span>
              <DateText value={shown.from} /> to <DateText value={shown.to} />
            </span>
          </p>
          <StatementView
            statement={shown}
            source={source}
            refreshing={!statement}
          />
        </>
      ) : (
        !problem && (
          <div className="rounded-card bg-surface shadow-card">
            <ResourceView resource={loaded}>{() => null}</ResourceView>
          </div>
        )
      )}
    </>
  );
}

/** Send, export and print what is shown. Off until there is a statement. */
function Actions({
  target,
  canEmail,
}: {
  target: ActionStatement | undefined;
  canEmail: boolean;
}) {
  const { busy, pdf, excel, email, print, dialogs } = useStatementActions();
  return (
    <div className="flex flex-wrap gap-2 max-sm:w-full max-sm:*:grow">
      {canEmail && (
        <Button
          icon={Mail}
          disabled={!target}
          onClick={() => target && email(target)}
        >
          Email
        </Button>
      )}
      <Button
        icon={FileSpreadsheet}
        disabled={!target}
        pending={busy === "excel"}
        onClick={() => target && excel(target)}
      >
        Excel
      </Button>
      <Button
        icon={Printer}
        disabled={!target}
        onClick={() => target && print(target)}
      >
        Print
      </Button>
      <Button
        icon={Download}
        variant="primary"
        disabled={!target}
        pending={busy === "pdf"}
        onClick={() => target && pdf(target)}
      >
        Download PDF
      </Button>
      {dialogs}
    </div>
  );
}
