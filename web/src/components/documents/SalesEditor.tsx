import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useNavigate } from "react-router-dom";

import { AddCustomerDialog } from "@/components/customers/AddCustomerDialog";
import {
  DocumentEditor,
  type EditorWords,
} from "@/components/documents/DocumentEditor";
import { Picker } from "@/components/ui/Combobox";
import { Field } from "@/components/ui/Field";
import { Money } from "@/components/ui/Figures";
import { useAction } from "@/hooks/useAction";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { termDays } from "@/lib/customers/form";
import {
  documentSchema,
  documentToForm,
  isBlankLine,
  newDocument,
  type DocumentValues,
  type SavedDocument,
} from "@/lib/documents/form";
import { startingTax } from "@/lib/documents/tax";
import { addDays } from "@/lib/formats";
import { plainDecimal } from "@/lib/numbers";
import { useToast } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import {
  customerName,
  getCustomer,
  searchCustomers,
  type Customer,
} from "@/services/customers";

interface SavedSale extends SavedDocument {
  id: string;
  customer_id: string;
  transaction_date: string;
  due_date: string;
  status: string;
}

const WORDS = {
  quotes: {
    noun: "quote",
    date: "Quote date",
    dueDate: "Valid until",
    reference: "Their RFQ or RFP number",
  },
  invoices: {
    noun: "invoice",
    date: "Invoice date",
    dueDate: "Due date",
    reference: "Their order or RFQ number",
  },
};

/** Writes or changes a quote or an invoice. */
export function SalesEditor<Saved extends SavedSale>({
  path,
  saved,
  reference,
  customer: opened,
  save,
  issue,
}: {
  path: "quotes" | "invoices";
  /** The one being changed. Left out for a new one. */
  saved?: Saved;
  /** The customer's own number for it, which the two kinds name differently. */
  reference?: string | null | undefined;
  /** Who it is for, when that is known already. */
  customer: Customer | undefined;
  save: (values: DocumentValues) => Promise<Saved>;
  /** Marks it as sent. */
  issue: (id: string) => Promise<unknown>;
}) {
  const { context, can } = useOrganisation();
  const navigate = useNavigate();
  const toast = useToast();
  const { act } = useAction();
  const [customer, setCustomer] = useState(opened);
  const [adding, setAdding] = useState(false);

  const invoices = path === "invoices";
  const { noun, ...words } = WORDS[path];
  const settings = context.documents;

  const profileIn = (who: Customer | undefined, currency: string) =>
    who?.billing_profiles?.find((profile) => profile.currency === currency);
  const taxIn = (who: Customer | undefined, currency: string) =>
    startingTax(currency, profileIn(who, currency)?.tax_treatment);
  /** Invoices follow the customer's terms, quotes the organisation's. */
  const daysIn = (who: Customer | undefined, currency: string) => {
    if (!invoices) return settings.quoteValidDays;
    const profile = profileIn(who, currency);
    return profile ? termDays(profile.payment_terms) : settings.invoiceDueDays;
  };
  /** What they can be billed in: where they have a profile and it is turned on. */
  const currenciesOf = (who: Customer | undefined) => {
    if (!who) return context.currencies;
    const own = context.currencies.filter(
      (code) => code === who.currency || profileIn(who, code)
    );
    return own.length > 0 ? own : [who.currency];
  };
  const currencyOf = (who: Customer | undefined) => {
    const usable = currenciesOf(who);
    const own = who?.currency ?? "KES";
    return usable.includes(own) ? own : (usable[0] ?? own);
  };

  const form = useForm({
    resolver: zodResolver(
      documentSchema({
        missingParty: "Choose a customer.",
        dueTooEarly: invoices
          ? "The due date cannot be before the invoice date."
          : "This cannot be before the quote date.",
      })
    ),
    defaultValues: saved
      ? documentToForm(saved, {
          partyId: saved.customer_id,
          date: saved.transaction_date,
          dueDate: saved.due_date,
          reference: reference ?? "",
        })
      : {
          ...newDocument({
            today: context.reportingDate,
            currency: currencyOf(opened),
            days: daysIn(opened, currencyOf(opened)),
            tax: taxIn(opened, currencyOf(opened)),
            terms: invoices ? settings.invoiceTerms : settings.quoteTerms,
          }),
          partyId: opened?.id ?? "",
        },
  });
  const { errors, isDirty, isSubmitted, dirtyFields } = form.formState;
  const markSaved = useUnsavedChanges(isDirty);
  const currency = useWatch({ control: form.control, name: "currency" });

  /** A due date nobody typed follows the date and the terms. */
  const followTerms = (
    who: Customer | undefined,
    code: string,
    date: string
  ) => {
    if (saved || dirtyFields.dueDate || !date) return;
    form.resetField("dueDate", {
      defaultValue: addDays(date, daysIn(who, code)),
    });
  };

  const changeCurrency = (who: Customer | undefined, code: string) => {
    const tax = taxIn(who, code);
    form.getValues("lines").forEach((line, place) => {
      if (isBlankLine(line)) form.setValue(`lines.${place}.taxType`, tax);
    });
    followTerms(who, code, form.getValues("date"));
  };

  const choose = (who: Customer) => {
    setCustomer(who);
    const code = currencyOf(who);
    form.setValue("partyId", who.id, {
      shouldDirty: true,
      shouldValidate: isSubmitted,
    });
    form.setValue("currency", code, { shouldDirty: true });
    changeCurrency(who, code);
  };

  const pick = async (id: string) => {
    const found = await act(id, () => getCustomer(id), "");
    if (found) choose(found.answer.customer);
  };

  const onSave = async (values: DocumentValues, alsoIssue: boolean) => {
    const next = await save(values);
    markSaved();
    const to = `/${path}/${next.id}`;
    // It is saved either way: if issuing fails, its page says it is a draft.
    if (alsoIssue) {
      await act(
        next.id,
        () => issue(next.id),
        `The ${noun} is saved and marked as sent.`
      );
    } else {
      toast.success(`The ${noun} is saved.`);
    }
    void navigate(to, { replace: true });
  };

  const sameCustomer =
    saved !== undefined && customer?.id === saved.customer_id;
  const listed = currenciesOf(customer);
  const settingsRate = context.kesRates[currency];
  const owed = customer && Number(customer.balance) > 0;
  const editorWords: EditorWords = { party: "Customer", ...words };

  return (
    <>
      <DocumentEditor
        path={path}
        form={form}
        words={editorWords}
        party={
          <Field
            label="Customer"
            required
            error={errors.partyId?.message}
            hint={
              customer && (
                <>
                  {[customer.email, customer.phone].filter(Boolean).join(" · ")}
                  {owed && (
                    <>
                      {(customer.email ?? customer.phone) && " · "}
                      Balance{" "}
                      <Money
                        amount={customer.balance}
                        currency={customer.currency}
                      />
                    </>
                  )}
                </>
              )
            }
          >
            {(control) => (
              <Picker
                control={{
                  ...control,
                  placeholder: "Search by name, code or email",
                }}
                selected={
                  customer && { id: customer.id, label: customerName(customer) }
                }
                source="customers"
                load={searchCustomers}
                none="No active customer matches."
                extra={{
                  label: "Add a customer",
                  onSelect: () => setAdding(true),
                }}
                onSelect={({ id }) => void pick(id)}
              />
            )}
          </Field>
        }
        currencies={listed.includes(currency) ? listed : [currency, ...listed]}
        currencyLocked={sameCustomer}
        currencyHint={
          sameCustomer
            ? `The currency of a saved ${noun} cannot change.`
            : customer && context.currencies.length > listed.length
              ? "Their page is where other currencies are added."
              : undefined
        }
        onCurrency={(code) => changeCurrency(customer, code)}
        onDate={(date) => followTerms(customer, currency, date)}
        exchangeRate={
          invoices && !saved && currency !== "KES"
            ? {
                hint: settingsRate
                  ? `Only for the VAT report. Empty uses ${plainDecimal(settingsRate)} from Settings.`
                  : "Only for the VAT report.",
              }
            : undefined
        }
        vatRate={saved?.vat_enabled ? (saved.vat_rate ?? null) : null}
        startTax={taxIn(customer, currency)}
        catalogue={can({ modules: ["products"] })}
        issued={saved !== undefined && saved.status !== "draft"}
        issueLabel="Save and mark as sent"
        note={
          saved &&
          saved.status !== "draft" &&
          `This ${noun} was already sent. Your changes are kept in the history, and the customer does not get them until you email it again.`
        }
        cancelTo={saved ? `/${path}/${saved.id}` : `/${path}`}
        onSave={onSave}
      />
      {adding && (
        <AddCustomerDialog
          onClose={() => setAdding(false)}
          onAdded={(added) => {
            setAdding(false);
            toast.success(`${customerName(added)} is added.`);
            choose(added);
          }}
        />
      )}
    </>
  );
}
