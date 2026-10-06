/**
 * DocumentEditor — unified editor for both Invoice and Quote documents.
 *
 * Single Responsibility: manages form state and delegates rendering
 * to sub-components (LineItemsTable, DocumentTotalsPanel, CustomerSelector).
 *
 * Open/Closed: extend via `type` prop — never duplicate this component.
 */

import {
  CustomerSelector,
  type SelectedCustomer,
} from "@/components/modals/CustomerSelector";
import { Button } from "@/components/ui/Button";
import { CalendarPicker } from "@/components/ui/CalendarPicker";
import { lineTaxValidationError, vatRateValidationError } from "@/lib/taxUtils";
import { ArrowLeft, Eye, Save } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Divider } from "../ui/Divider";
import { DocumentOwnerHeader } from "./DocumentOwnerHeader";
import { DocumentViewer, type DocumentViewerData } from "./DocumentViewer";
import { DocumentTotalsPanel } from "./layout/document-totals";
import { LineItemsTable } from "./layout/line-items-table";
import {
  buildVatLabel,
  calcLineTotal,
  calcSubtotalVat,
  calculateTotals,
  createEmptyRow,
  MAX_TERMS_LENGTH,
  NOTES_LABEL,
  NOTES_PLACEHOLDER,
  TERMS_LABEL,
  TERMS_PLACEHOLDER,
  roundMoney,
  validateDocument,
  type LineItemRow,
} from "./utils";

import { useDocumentDays } from "@/hooks/organisation-context";
import { useUnsavedWhenChanged } from "@/lib/unsaved-changes";
import { useOwnerProfile } from "@/hooks/owner-profile-context";
import { addIsoDays, getDefaultDueDate, getTodayString } from "@/lib/dateUtils";
import { currencyOptions, type Currency } from "@/lib/enums";
import { Input } from "../ui/Input";
import { Toggle } from "../ui/Toggle";

// Types
export interface DocumentLineItemPayload {
  itemName: string;
  description: string;
  quantity: number;
  unitPrice: number;
  taxType: string;
  productId?: string | null;
}

export interface DocumentPayload {
  customerId: string;
  transactionDate: string;
  dueDate: string;
  currency: Currency;
  // rfqNumber?: string;
  notes?: string;
  termsAndConditions?: string;
  discountType?: "amount" | "percentage";
  discountAmount?: number;
  discountPercentage?: number;
  vatEnabled: boolean;
  vatRate: number | null | undefined;
  vatComplianceRef?: string | null;
  lineItems: DocumentLineItemPayload[];
}

export interface DocumentInitialData {
  documentReference?: string;
  customerId?: string;
  customer?: {
    display_name: string;
    // Optional on the customer record, so absent for anyone stored without
    // contact details; the API returns null rather than omitting them.
    email?: string | null;
    phone?: string | null;
    address?: string;
    currency?: string | null;
  };
  transactionDate?: string;
  dueDate?: string;
  currency?: Currency;
  // rfqNumber?: string;
  notes?: string;
  termsAndConditions?: string;
  vatEnabled?: boolean;
  vatRate?: number | null;
  vatComplianceRef?: string | null;
  discountType?: "amount" | "percentage" | null;
  discountAmount?: number | null;
  discountPercentage?: number | null;
  lineItems?: {
    id: string;
    itemName?: string;
    description: string;
    quantity: number;
    unitPrice: number;
    taxType?: string;
    productId?: string | null;
  }[];
}

interface DocumentEditorProps {
  type: "invoice" | "quote";
  initialData?: DocumentInitialData;
  onSave: (payload: DocumentPayload) => Promise<void>;
  isLoading: boolean;
  restrictedMode?: boolean;
}

const TEXTAREA_CLASS =
  "w-full p-4 border border-gray-300 rounded-xl text-sm leading-5 outline-none focus:border-priori-purple resize-y placeholder-gray-400 disabled:bg-gray-50";

// Component

export function DocumentEditor({
  type,
  initialData,
  onSave,
  isLoading,
  restrictedMode = false,
}: Readonly<DocumentEditorProps>) {
  const label = type === "invoice" ? "INVOICE" : "QUOTE";
  const referenceLabel = type === "invoice" ? "INV" : "QT";

  // State
  const [customerId, setCustomerId] = useState(initialData?.customerId ?? "");

  const [transactionDate, setTransactionDate] = useState<string>(() => {
    const now = Date.now();
    return initialData?.transactionDate ?? getTodayString(now);
  });

  // New documents start with the organisation's terms (Settings › Documents).
  const documentDays = useDocumentDays();
  const termDays =
    type === "invoice" ? documentDays.invoiceDueDays : documentDays.quoteValidDays;
  const dueDateTouched = useRef(false);

  const [dueDate, setDueDate] = useState<string>(() => {
    const now = Date.now();
    return initialData?.dueDate ?? getDefaultDueDate(termDays, now);
  });

  const [currency, setCurrency] = useState<Currency>(
    (initialData?.customer?.currency as Currency | undefined) ??
    initialData?.currency ??
    "KES"
  );
  // const [rfqNumber, setRfqNumber] = useState(initialData?.rfqNumber ?? "");
  const [notes, setNotes] = useState(initialData?.notes ?? "");
  const [termsAndConditions, setTermsAndConditions] = useState(
    initialData?.termsAndConditions ?? ""
  );

  const [vatEnabled, setVatEnabled] = useState<boolean>(
    initialData?.vatEnabled ?? false
  );

  const isEditing = !!initialData?.documentReference;
  const { profile } = useOwnerProfile();


  const [vatRatePct, setVatRatePct] = useState<string>(() => {
    const fraction = initialData?.vatRate;
    if (fraction != null) {
      return String(Number((fraction * 100).toFixed(4)));
    }
    return "16";
  });

  const [vatComplianceRef, setVatComplianceRef] = useState<string>(
    initialData?.vatComplianceRef ?? ""
  );

  const [discountType, setDiscountType] = useState<
    "amount" | "percentage" | null
  >(initialData?.discountType ?? null);
  const [discountValue, setDiscountValue] = useState<string>(
    initialData?.discountType === "amount"
      ? String(initialData?.discountAmount ?? "")
      : initialData?.discountType === "percentage"
        ? String(initialData?.discountPercentage ?? "")
        : ""
  );

  const transactionDateTouched = useRef(false);

  useEffect(() => {
    if (isEditing || transactionDateTouched.current || !profile?.reportingDate) return;
    setTransactionDate(profile.reportingDate);
    if (!dueDateTouched.current) {
      setDueDate(addIsoDays(profile.reportingDate, termDays));
    }
  }, [isEditing, profile?.reportingDate, termDays]);

  // Default new documents to the owner's (our own) VAT settings: the
  // toggle, the rate and the compliance ref all seed from the profile
  // until the user touches them. Editing an existing document never
  // re-defaults, and the seed runs at most once.
  // Seed the terms box from Settings on new documents, once, and never
  // over something the user has already typed or an existing document.
  const termsTouched = useRef(false);
  const termsDefaulted = useRef(false);
  useEffect(() => {
    if (isEditing || termsTouched.current || termsDefaulted.current) return;
    if (initialData?.termsAndConditions != null) return;
    const orgTerms = (
      type === "invoice" ? documentDays.invoiceTerms : documentDays.quoteTerms
    )?.trim();
    if (!orgTerms) return;
    termsDefaulted.current = true;
    setTermsAndConditions(orgTerms);
  }, [
    isEditing,
    initialData?.termsAndConditions,
    type,
    documentDays.invoiceTerms,
    documentDays.quoteTerms,
  ]);

  const vatRefTouched = useRef(false);
  const vatDefaulted = useRef(false);
  useEffect(() => {
    if (isEditing || vatRefTouched.current || vatDefaulted.current) return;
    if (initialData?.vatComplianceRef != null) return;
    if (initialData?.vatRate != null || initialData?.vatEnabled != null) return;
    if (!profile) return;
    vatDefaulted.current = true;
    if (profile.taxPin) setVatComplianceRef(profile.taxPin);
    if (profile.vatRate) {
      setVatRatePct(String(Number((profile.vatRate * 100).toFixed(4))));
    }
    if (profile.vatEnabled != null) setVatEnabled(Boolean(profile.vatEnabled));
  }, [
    isEditing,
    initialData?.vatComplianceRef,
    initialData?.vatEnabled,
    initialData?.vatRate,
    profile,
  ]);


  const [lineItems, setLineItems] = useState<LineItemRow[]>(() => {
    if (initialData?.lineItems?.length) {
      return initialData.lineItems.map((li) => ({
        key: li.id,
        itemName: li.itemName ?? li.description.split("\n")[0] ?? "",
        description: li.description,
        quantity: String(li.quantity),
        unitPrice: String(li.unitPrice),
        taxType: li.taxType ?? "no_tax",
        productId: li.productId ?? null,
      }));
    }
    return [createEmptyRow()];
  });


  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  // What the person has typed or picked; defaults seeded from Settings do not count on a new document.
  useUnsavedWhenChanged({
    customerId, currency, notes, discountType, discountValue,
    lines: lineItems.map(({ itemName, description, quantity, unitPrice, taxType }) => ({ itemName, description, quantity, unitPrice, taxType })),
    ...(isEditing ? { transactionDate, dueDate, termsAndConditions, vatEnabled, vatRatePct, vatComplianceRef } : {}),
  });
  const [isPreviewOpen, setIsPreviewOpen] = useState(false);

  // The selector owns the customer record; mirror it so the preview can
  // show who the document is addressed to before anything is saved.
  const [selectedCustomer, setSelectedCustomer] =
    useState<SelectedCustomer | null>(
      initialData?.customerId && initialData.customer
        ? {
          id: initialData.customerId,
          displayName: initialData.customer.display_name,
          currency: initialData.customer.currency ?? undefined,
          details: {
            address: initialData.customer.address,
            phone: initialData.customer.phone ?? undefined,
            email: initialData.customer.email ?? undefined,
          },
        }
        : null
    );

  const vatRateError = vatEnabled
    ? vatRateValidationError(vatRatePct, transactionDate)
    : undefined;

  const vatRateFraction = useMemo(() => {
    const pct = Number.parseFloat(vatRatePct);
    return Number.isFinite(pct) ? pct / 100 : 0;
  }, [vatRatePct]);

  const vatLabel = useMemo(
    () =>
      vatEnabled
        ? buildVatLabel(vatRateFraction, vatComplianceRef)
        : "VAT",
    [vatEnabled, vatRateFraction, vatComplianceRef]
  );

  // Derived totals (memoized). When the document-level VAT toggle is on,
  // VAT replaces per-line tax and is charged once on the discounted base,
  // mirroring the backend computation exactly.
  const totals = useMemo(() => {
    const base = calculateTotals(lineItems, discountType, discountValue);
    const taxTotal = vatEnabled
      ? calcSubtotalVat(
        base.subtotal - base.discountAmount,
        vatEnabled,
        vatRateFraction
      )
      : base.taxTotal;

    return {
      subtotal: base.subtotal,
      discountAmount: base.discountAmount,
      taxTotal,
      totalDue: roundMoney(base.subtotal - base.discountAmount + taxTotal),
    };
  }, [lineItems, discountType, discountValue, vatEnabled, vatRateFraction]);


  /*
   * Preview data, derived from the live form rather than a saved record, so
   * the user can check the document before it exists. It reuses `totals`,
   * which is the same computation the payload is built from, so the preview
   * cannot disagree with what gets stored.
   */
  const previewData: DocumentViewerData = useMemo(
    () => ({
      documentReference: initialData?.documentReference,
      customerId,
      customer: selectedCustomer
        ? {
          display_name: selectedCustomer.displayName,
          address: selectedCustomer.details?.address,
          phone: selectedCustomer.details?.phone,
          email: selectedCustomer.details?.email,
        }
        : undefined,
      transactionDate,
      dueDate,
      currency,
      notes: notes.trim() || undefined,
      termsAndConditions: termsAndConditions.trim() || undefined,
      discountType,
      discountAmount:
        discountType === "amount" ? totals.discountAmount : undefined,
      discountPercentage:
        discountType === "percentage"
          ? Number.parseFloat(discountValue) || 0
          : undefined,
      subtotal: totals.subtotal,
      taxTotal: totals.taxTotal,
      totalDue: totals.totalDue,
      vatEnabled,
      vatRate: vatEnabled ? vatRateFraction : null,
      vatComplianceRef: vatComplianceRef.trim() || null,
      lineItems: lineItems
        .filter((r) => r.description.trim() || r.itemName.trim())
        .map((r) => ({
          id: r.key,
          itemName: r.itemName.trim(),
          description: r.description.trim(),
          quantity: Number.parseFloat(r.quantity) || 0,
          unitPrice: Number.parseFloat(r.unitPrice) || 0,
          taxType: r.taxType,
          lineTotal: calcLineTotal(r.quantity, r.unitPrice),
        })),
    }),
    [
      initialData?.documentReference,
      customerId,
      selectedCustomer,
      transactionDate,
      dueDate,
      currency,
      notes,
      termsAndConditions,
      discountType,
      discountValue,
      totals,
      vatEnabled,
      vatRateFraction,
      vatComplianceRef,
      lineItems,
    ]
  );

  // Line item handlers
  const addRow = () => setLineItems((prev) => [...prev, createEmptyRow()]);

  const removeRow = (key: string) =>
    setLineItems((prev) => prev.filter((r) => r.key !== key));

  const updateRow = (key: string, field: keyof LineItemRow, value: string) =>
    setLineItems((prev) =>
      prev.map((r) => (r.key === key ? { ...r, [field]: value } : r))
    );

  /**
   * Runs the full validation pass and publishes the result. Returns whether
   * the document is currently saveable, so Preview and Save share one set
   * of rules instead of drifting apart.
   */
  const runValidation = (): boolean => {
    const validationErrors = validateDocument(
      customerId,
      transactionDate,
      dueDate,
      lineItems,
      type === "quote" // quotes require itemName
    );

    const validItems = lineItems.filter(
      (r) => r.description.trim() || r.itemName.trim()
    );

    if (vatRateError) validationErrors.vatRate = vatRateError;
    if (!vatEnabled) {
      for (const item of validItems) {
        const taxError = lineTaxValidationError(item.taxType, transactionDate);
        if (taxError) validationErrors[`item_${item.key}_tax`] = taxError;
      }
    }

    setErrors(validationErrors);
    return Object.keys(validationErrors).length === 0;
  };

  const handlePreview = () => {
    setSubmitError(null);
    if (!runValidation()) return;
    setIsPreviewOpen(true);
  };

  // Submit
  const handleSubmit = async () => {
    setSubmitError(null);
    if (!runValidation()) return;

    const validItems = lineItems.filter(
      (r) => r.description.trim() || r.itemName.trim()
    );

    const items: DocumentLineItemPayload[] = validItems.map((r) => ({
      itemName: r.itemName.trim(),
      description: r.description.trim(),
      quantity: Number.parseFloat(r.quantity),
      unitPrice: Number.parseFloat(r.unitPrice),
      taxType: r.taxType || "no_tax",
      productId: r.productId ?? null,
    }));

    const payload: DocumentPayload = {
      customerId,
      transactionDate,
      dueDate,
      currency,
      vatEnabled,
      vatRate: vatEnabled ? vatRateFraction : null,
      vatComplianceRef: vatComplianceRef.trim() || null,
      lineItems: items,
      // No RFQ input is rendered yet; pass the persisted value through so
      // an update never silently drops it.
      // rfqNumber: initialData?.rfqNumber,
      notes: notes.trim() || undefined,
      termsAndConditions: termsAndConditions.trim() || undefined,
      discountType: discountType ?? undefined,
      discountAmount:
        discountType === "amount"
          ? Number.parseFloat(discountValue) || undefined
          : undefined,
      discountPercentage:
        discountType === "percentage"
          ? Number.parseFloat(discountValue) || undefined
          : undefined,
    };

    try {
      await onSave(payload);
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Failed to save. Please try again."
      );
    }
  };

  /*
   * Preview takes over the page rather than opening over it: the editor is
   * a full-width document, and a dialog big enough to show one honestly is
   * just the page with an overlay in front of it.
   */
  if (isPreviewOpen) {
    return (
      <div className="flex flex-col gap-6 font-sans">
        <div className="flex flex-wrap justify-between items-center gap-4">
          <Button
            type="button"
            variant="outline-secondary"
            onClick={() => setIsPreviewOpen(false)}
          >
            <ArrowLeft size={18} /> Back to editing
          </Button>

          {!restrictedMode && (
            <Button
              type="button"
              variant="primary"
              onClick={handleSubmit}
              loading={isLoading}
            >
              <Save size={18} /> Save &amp; Continue
            </Button>
          )}
        </div>

        {submitError && (
          <div className="px-4 py-3 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
            {submitError}
          </div>
        )}

        <DocumentViewer type={type} data={previewData} />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6 font-sans">
      <div className="bg-white rounded-[20px] border-2 border-purple-25 overflow-hidden shadow-sm">
        {/* Top Section */}
        <div className="p-6 flex justify-between">
          <DocumentOwnerHeader editable={!restrictedMode} />
          <h2 className="text-2xl font-black text-priori-purple tracking-wider mb-1 uppercase">
            {label}
          </h2>
        </div>

        <div className="p-6">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Document To (Customer Selector) */}
            <CustomerSelector
              label="To"
              initialCustomerId={initialData?.customerId}
              initialCustomerName={initialData?.customer?.display_name}
              initialCustomerDetails={
                initialData?.customer
                  ? {
                    address: initialData.customer.address,
                    // CustomerSelector treats these as absent-or-string;
                    // the API's null means the same thing here.
                    phone: initialData.customer.phone ?? undefined,
                    email: initialData.customer.email ?? undefined,
                  }
                  : null
              }
              onChange={(id: string, cur?: string) => {
                setCustomerId(id);

                if (cur && currencyOptions.some((option) => option.value === cur)) {
                  setCurrency(cur as Currency);
                }
              }}
              onCustomerChange={setSelectedCustomer}
              restrictedMode={restrictedMode}
              error={errors.customer}
            />


            {/* Metadata Row */}
            <div className="flex flex-col gap-2 items-end">
              <div className="grid grid-cols-[max-content_minmax(0,1fr)] gap-4 items-center w-full max-w-130">

                {/* Reference */}
                <label className="text-sm font-bold leading-5 text-gray-800 text-right whitespace-nowrap">
                  {`${referenceLabel} No.`}
                </label>
                <Input
                  value={initialData?.documentReference ?? "Autogenerated"}
                  disabled
                  readOnly
                />

                {/* Transaction Date */}
                <label
                  htmlFor="order-date"
                  className="text-sm font-bold leading-5 text-gray-800 text-right whitespace-nowrap"
                >
                  Transaction Date
                </label>
                <CalendarPicker
                  id="transaction-date"
                  variant="form"
                  value={transactionDate}
                  onChange={(d) => {
                    setTransactionDate(d);
                    transactionDateTouched.current = true;
                  }}
                  disabled={restrictedMode}
                  error={errors.transactionDate}
                  aria-label="Transaction date"
                  today={profile?.reportingDate}
                />

                {/* Due Date */}
                <label
                  htmlFor="due-date"
                  className="text-sm font-bold leading-5 text-gray-800 text-right whitespace-nowrap"
                >
                  Due Date
                </label>
                <CalendarPicker
                  id="due-date"
                  variant="form"
                  value={dueDate}
                  onChange={(d) => {
                    dueDateTouched.current = true;
                    setDueDate(d);
                  }}
                  disabled={restrictedMode}
                  error={errors.dueDate}
                  aria-label="Due date"
                  today={profile?.reportingDate}
                />

                {/* RFQ/RFP Number */}
                {/* <label
                  htmlFor="rfq-input"
                  className="text-sm font-bold leading-5 text-gray-800 text-right whitespace-nowrap"
                >
                  RFQ/RFP Number
                </label>
                <Input
                  id="rfq-input"
                  type="text"
                  value={rfqNumber}
                  onChange={(e) => setRfqNumber(e.target.value)}
                  disabled={restrictedMode}
                  error={errors.rfqNumber}
                /> */}

                {/* VAT Toggle */}
                <label
                  htmlFor="vat-enabled"
                  className="text-sm font-bold leading-5 text-gray-800 text-right whitespace-nowrap"
                >
                  Add VAT
                </label>

                <Toggle
                  id="vat-enabled"
                  checked={vatEnabled}
                  onChange={setVatEnabled}
                  disabled={restrictedMode}
                  error={errors.vatEnabled}
                  aria-label="Add VAT"
                />
              </div>
            </div>
          </div>
        </div>

        <Divider />

        {/* Line Items */}
        <div className="p-6 flex flex-col gap-6">
          <h3 className="text-xl leading-7 font-bold text-gray-800">
            Item Details
          </h3>
          {errors.lineItems && (
            <p className="text-xs text-red-500">{errors.lineItems}</p>
          )}

          <LineItemsTable
            lineItems={lineItems}
            errors={errors}
            restrictedMode={restrictedMode}
            enableInlineTax={!vatEnabled}
            taxPointDate={transactionDate}
            onAddRow={addRow}
            onRemoveRow={removeRow}
            onUpdateRow={updateRow}
          />

          {/* Totals */}
          <DocumentTotalsPanel
            totals={totals}
            currency={currency}
            discountType={discountType}
            discountValue={discountValue}
            vatEnabled={vatEnabled}
            vatLabel={vatLabel}
            restrictedMode={restrictedMode}
            onDiscountTypeChange={setDiscountType}
            onDiscountValueChange={setDiscountValue}
            onDiscountRemove={() => {
              setDiscountType(null);
              setDiscountValue("");
            }}
            onAddDiscount={() => setDiscountType("percentage")}
          />
        </div>

        {/* Terms of Service, then Notes — the order they print in. */}
        <div className="px-8 py-6 flex flex-col gap-6">
          <div>
            <label
              htmlFor="terms-input"
              className="block text-sm font-bold text-gray-800 mb-3"
            >
              {TERMS_LABEL}
            </label>
            <textarea
              id="terms-input"
              value={termsAndConditions}
              onChange={(e) => {
                termsTouched.current = true;
                setTermsAndConditions(e.target.value);
              }}
              placeholder={TERMS_PLACEHOLDER}
              rows={4}
              maxLength={MAX_TERMS_LENGTH}
              disabled={restrictedMode}
              className={TEXTAREA_CLASS}
            />
          </div>

          <div>
            <label
              htmlFor="notes-input"
              className="block text-sm font-bold text-gray-800 mb-3"
            >
              {NOTES_LABEL}
            </label>
            <textarea
              id="notes-input"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder={NOTES_PLACEHOLDER}
              rows={2}
              disabled={restrictedMode}
              className={TEXTAREA_CLASS}
            />
          </div>
        </div>

        {/* Submit Error */}
        {
          submitError && (
            <div className="px-4 py-3 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
              {submitError}
            </div>
          )
        }

        {/* Footer Actions */}
        <div className="flex justify-end items-center gap-4 px-8 py-6">
          <Button
            type="button"
            variant="outline"
            onClick={handlePreview}
          >
            <Eye size={18} /> Preview
          </Button>

          {!restrictedMode && (
            <Button
              type="button"
              variant="primary"
              onClick={handleSubmit}
              loading={isLoading}
            >
              <Save size={18} /> Save &amp; Continue
            </Button>
          )}
        </div>
      </div >
    </div >
  );
}