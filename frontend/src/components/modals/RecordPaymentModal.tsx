import { CalendarPicker } from "@/components/ui/CalendarPicker";
import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { Label } from "@/components/ui/Label";
import { Select } from "@/components/ui/Select";
import { useReportingDate } from "@/hooks/useReportingDate";
import { recordPayment as recordExpensePayment, type ExpensePaymentPayload } from "@/services/expenseApi";
import { recordPayment as recordInvoicePayment, type PaymentCreatePayload as InvoicePaymentPayload } from "@/services/invoiceApi";
import { CreditCard } from "lucide-react";
import { startTransition, useEffect, useRef, useState } from "react";

interface RecordPaymentModalProps {
    isOpen: boolean;
    onClose: () => void;
    entityId: string;
    entityType: "invoice" | "expense";
    balanceDue: number;
    currency: string;
    prefillAmount?: number;
    reference?: string;
    onSuccess: () => void;
}

const PAYMENT_METHODS = [
    { value: "cash", label: "Cash" },
    { value: "bank_transfer", label: "Bank Transfer" },
    { value: "check", label: "Check" },
    { value: "card", label: "Card" },
    { value: "mobile_money", label: "Mobile Money" },
    { value: "other", label: "Other" },
];

export function RecordPaymentModal({
    isOpen,
    onClose,
    entityId,
    entityType,
    balanceDue,
    prefillAmount,
    onSuccess
}: RecordPaymentModalProps) {
    const reportingDate = useReportingDate()

    const [amount, setAmount] = useState(String(prefillAmount ?? balanceDue));
    const [paymentDate, setPaymentDate] = useState(() => reportingDate);
    const [paymentMethod, setPaymentMethod] = useState("bank_transfer");
    const [reference, setReference] = useState("");
    const [notes, setNotes] = useState("");
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const latestReportingDateRef = useRef(reportingDate);
    const paymentDateTouchedRef = useRef(false);

    useEffect(() => {
        latestReportingDateRef.current = reportingDate;
    }, [reportingDate]);

    useEffect(() => {
        if (!isOpen) return
        const defaultPaymentDate = latestReportingDateRef.current;

        startTransition(() => {
            paymentDateTouchedRef.current = false;

            setAmount(String(prefillAmount ?? balanceDue));
            setPaymentDate(defaultPaymentDate);
            setReference("");
            setNotes("");
            setPaymentMethod("bank_transfer");
            setError(null);
        })

    }, [isOpen, prefillAmount, balanceDue]);

    useEffect(() => {
        if (!isOpen || paymentDateTouchedRef.current) return

        setPaymentDate(reportingDate);
    }, [reportingDate, isOpen]);

    const parsedAmount = parseFloat(amount);
    const handleRecord = async () => {
        setError(null);
        if (isNaN(parsedAmount) || parsedAmount <= 0) {
            setError("Amount must be greater than 0");
            return;
        }

        setIsSubmitting(true);
        try {
            if (entityType === "invoice") {
                const payload: InvoicePaymentPayload = {
                    amount: parsedAmount,
                    paymentDate,
                    paymentMethod,
                    reference: reference || undefined,
                    notes: notes || undefined,
                };
                await recordInvoicePayment(entityId, payload);
            } else {
                const payload: ExpensePaymentPayload = {
                    amount: parsedAmount,
                    paymentDate,
                    reference: reference || undefined,
                    notes: notes || undefined,
                };
                await recordExpensePayment(entityId, payload);
            }
            onSuccess();
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed to record payment");
        } finally {
            setIsSubmitting(false);
        }
    };

    return (
        <Dialog
            isOpen={isOpen}
            onClose={onClose}
            title="Record Payment"
            icon={<CreditCard size={24} />}
            size="lg"
            confirmLabel="Save Payment"
            cancelLabel="Cancel"
            onConfirm={handleRecord}
            isLoading={isSubmitting}
        >
            <div className="space-y-6 bg-white p-6 rounded-xl border border-gray-200">
                {error && (
                    <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">{error}</div>
                )}

                <div className="space-y-2">
                    <Label htmlFor="payment-amount" className="font-bold text-sm">
                        Amount
                    </Label>
                    <Input
                        id="payment-amount"
                        type="number"
                        step="0.01"
                        value={amount}
                        onChange={(e) => setAmount(e.target.value)}
                        placeholder="Enter amount"
                    />
                </div>

                <div className="space-y-2">
                    <Label htmlFor="payment-date" className="font-bold text-sm">Date</Label>
                    <CalendarPicker
                        id="payment-date"
                        variant="form"
                        value={paymentDate}
                        onChange={(date) => {
                            paymentDateTouchedRef.current = true;
                            setPaymentDate(date);
                        }}
                        today={reportingDate}
                        aria-label="Payment date"
                    />
                </div>



                {/* payment_method: invoice payments only. */}
                {entityType === "invoice" && (
                    <div className="space-y-2">
                        <Label htmlFor="payment-method" className="font-bold text-sm">Payment Method</Label>
                        <Select
                            id="payment-method"
                            value={paymentMethod}
                            onChange={(e) => setPaymentMethod(e.target.value)}
                            options={PAYMENT_METHODS}
                        />
                    </div>
                )}

                <div className="space-y-2">
                    <Label htmlFor="payment-reference" className="font-bold text-sm">
                        Reference (optional)
                    </Label>
                    <Input
                        id="payment-reference"
                        type="text"
                        value={reference}
                        onChange={(e) => setReference(e.target.value)}
                        placeholder="Transaction ID, cheque number..."
                    />
                </div>

                <div className="space-y-2">
                    <Label htmlFor="payment-notes" className="font-bold text-sm">Notes (optional)</Label>
                    <Input
                        id="payment-notes"
                        type="text"
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        placeholder="Additional notes..."
                    />
                </div>
            </div>
        </Dialog>
    );
}
