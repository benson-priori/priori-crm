/**
 * Quote builder. A quote belongs to an open deal, and every price comes from
 * the server: the preview uses the same sums as saving. Amounts are for the
 * first year and leave out tax.
 */

import { Plus, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { ICON } from "@/components/layout/sidebar-styles";
import { Button } from "@/components/ui/Button";
import { InlineSelect } from "@/components/ui/InlineSelect";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/LoadingState";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { useDebounce } from "@/hooks/useDebounce";
import { cn } from "@/lib/utils";
import {
    QUOTE_CURRENCIES,
    formatQuoteMoney,
    getPipelineDeals,
    getSalesPricing,
    priceQuote,
    saveQuote,
    type BillingPeriod,
    type PipelineDeal,
    type PricedQuote,
    type QuoteCurrency,
    type QuotableProduct,
    type QuoteLineInput,
} from "@/services/salesDeskApi";

export default function SalesDeskQuoteBuilderPage() {

    // Set when the builder is opened from the pipeline deal drawer (#47).
    // Absent, the builder opens on the first open deal and the picker moves.
    const [searchParams] = useSearchParams();
    const linkedDealId = searchParams.get("deal");

    const [deals, setDeals] = useState<PipelineDeal[]>([]);
    const [products, setProducts] = useState<QuotableProduct[]>([]);
    const [annualDiscount, setAnnualDiscount] = useState(0);
    const [dealId, setDealId] = useState<string | null>(linkedDealId);

    // Null follows the deal's own currency until the rep picks one.
    const [currencyChoice, setCurrencyChoice] = useState<QuoteCurrency | null>(null);
    const [draftLines, setDraftLines] = useState<QuoteLineInput[] | null>(null);

    const [priced, setPriced] = useState<PricedQuote | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [isPricing, setIsPricing] = useState(false);
    const [isSaving, setIsSaving] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [priceError, setPriceError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const [revision, setRevision] = useState(0);

    /** A fresh line at the first catalogued product and a round seat count. */
    const newLine = useCallback(
        (): QuoteLineInput => ({
            productId: products[0]?.id ?? "",
            quantity: 10,
            billing: "annual",
            discountPercent: 0,
        }),
        [products]
    );

    /**
     * The lines on screen. Held as null until the rep touches them so the
     * opening line can name a real product: the catalogue arrives after first
     * paint, and seeding a line before it would offer an empty product.
     */
    const lines = useMemo(
        () => draftLines ?? (products.length > 0 ? [newLine()] : []),
        [draftLines, products, newLine]
    );

    const setLines = useCallback(
        (next: (previous: QuoteLineInput[]) => QuoteLineInput[]) =>
            setDraftLines((previous) =>
                next(previous ?? (products.length > 0 ? [newLine()] : []))
            ),
        [products, newLine]
    );

    // Open deals and the catalogue. Closed deals are excluded because the
    // server refuses to quote against them.
    useEffect(() => {
        let active = true;

        Promise.all([
            getPipelineDeals({ status: "open" }),
            getSalesPricing(),
        ])
            .then(([openDeals, pricing]) => {
                if (!active) return;
                setDeals(openDeals);
                setProducts(pricing.products);
                setAnnualDiscount(pricing.annual_discount_percent);
                setDealId((current) => current ?? openDeals[0]?.id ?? null);
                setError(null);
            })
            .catch((err) => {
                if (active)
                    setError(err instanceof Error ? err.message : "Failed to load the builder");
            })
            .finally(() => {
                if (active) setIsLoading(false);
            });

        return () => {
            active = false;
        };
    }, [revision]);

    const deal = deals.find((entry) => entry.id === dealId) ?? null;

    /** The discount is named on the control, not discovered later in the total. */
    const billingOptions = useMemo(
        () => [
            { value: "monthly", label: "Monthly" },
            { value: "annual", label: `Annual -${Math.round(annualDiscount)}%` },
        ],
        [annualDiscount]
    );

    const currency: QuoteCurrency | null = currencyChoice ?? deal?.billing_currency ?? null;
    const allQuantitiesValid = lines.every(
        (line) => Number.isInteger(line.quantity) && line.quantity >= 1
    );

    // Pricing is a round trip, so it is debounced: quantities and discounts are
    // typed a character at a time and a request per keystroke would both waste
    // the server and let answers land out of order.
    const pricingKey = useMemo(
        () => JSON.stringify({ currency, lines }),
        [currency, lines]
    );
    const debouncedKey = useDebounce(pricingKey, 300);
    const requestId = useRef(0);

    useEffect(() => {
        if (currency === null || lines.length === 0 || !allQuantitiesValid) {
            setPriced(null);
            return;
        }

        const id = ++requestId.current;
        setIsPricing(true);

        priceQuote(lines, currency)
            .then((next) => {
                // Only the newest request may write; an earlier one landing
                // late would otherwise show a stale total.
                if (id !== requestId.current) return;
                setPriced(next);
                setPriceError(null);
            })
            .catch((err) => {
                if (id !== requestId.current) return;
                setPriced(null);
                setPriceError(
                    err instanceof Error ? err.message : "Could not price those lines."
                );
            })
            .finally(() => {
                if (id === requestId.current) setIsPricing(false);
            });
        // The debounced key is the trigger; the values it encodes are read live.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [debouncedKey]);

    const setLine = (index: number, patch: Partial<QuoteLineInput>) =>
        setLines((previous) =>
            previous.map((line, position) =>
                position === index ? { ...line, ...patch } : line
            )
        );

    const removeLine = (index: number) =>
        setLines((previous) => previous.filter((_, position) => position !== index));

    const canSave =
        dealId !== null &&
        priced !== null &&
        allQuantitiesValid &&
        !isPricing &&
        !isSaving;

    const blockedReason = (() => {
        if (dealId === null) return "Pick a deal to quote against";
        if (!allQuantitiesValid) return "Every line needs a whole quantity of 1 or more";
        if (priced === null) return priceError ?? "Waiting for pricing";
        return undefined;
    })();

    const save = async () => {
        if (dealId === null || currency === null) {
            setError("Pick a deal to quote against.");
            return;
        }
        setIsSaving(true);
        setError(null);
        setNotice(null);
        try {
            const quote = await saveQuote({ dealId, currency, lines });
            setNotice(`Quote ${quote.quote_number} saved as a draft`);
            setDraftLines([newLine()]);
            setRevision((value) => value + 1);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Could not save that quote.");
        } finally {
            setIsSaving(false);
        }
    };

    if (isLoading) {
        return <LoadingState message="Loading the quote builder..." className="h-64" />;
    }

    return (
        <div className="flex flex-col gap-5">
            {error && (
                <div
                    role="alert"
                    className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
                >
                    {error}
                </div>
            )}
            {notice && (
                <div
                    role="status"
                    className="rounded-2xl border border-sd-success bg-sd-success-bg p-4 text-sm text-sd-success"
                >
                    {notice}
                </div>
            )}

            <div className="flex flex-col gap-5 xl:flex-row">
                {/* Builder */}
                <section className="min-w-0 flex-1 overflow-hidden rounded-2xl border border-sd-border bg-sd-card">
                    <div className="flex flex-wrap items-center gap-3 border-b border-sd-border px-5 py-3">
                        {/* Borderless per the design: reads as a heading, not a field. */}
                        <div className="min-w-55 flex-1">
                            <InlineSelect
                                aria-label="Deal to quote"
                                placeholder="Select a deal…"
                                value={dealId ?? ""}
                                onChange={(next) => {
                                    setDealId(next);
                                    // Follow the new deal's own currency again.
                                    setCurrencyChoice(null);
                                }}
                                options={deals.map((entry) => ({
                                    value: entry.id,
                                    label: `${entry.company_name} · ${entry.name}`,
                                }))}
                                triggerClassName="border-0 bg-transparent px-0 text-sm font-semibold hover:bg-transparent"
                            />
                        </div>

                        <div
                            role="radiogroup"
                            aria-label="Quote currency"
                            className="flex overflow-hidden rounded-xl border border-sd-border"
                        >
                            {QUOTE_CURRENCIES.map((code) => {
                                const isActive = code === currency;
                                return (
                                    <button
                                        key={code}
                                        type="button"
                                        role="radio"
                                        aria-checked={isActive}
                                        onClick={() => setCurrencyChoice(code)}
                                        className={cn(
                                            "px-3 py-1.5 text-xs font-semibold transition-colors",
                                            isActive
                                                ? "bg-sd-brand text-white"
                                                : "bg-sd-card text-sd-muted hover:text-sd-ink"
                                        )}
                                    >
                                        {code}
                                    </button>
                                );
                            })}
                        </div>
                    </div>

                    {priceError && (
                        <p className="border-b border-sd-border px-5 py-2.5 text-dense-sm text-sd-warn">
                            {priceError}
                        </p>
                    )}

                    <div className="overflow-x-auto">
                        <table className="w-full min-w-215 text-left">
                            <thead>
                                <tr className="border-b border-sd-border text-dense-md font-semibold text-sd-ink">
                                    <th scope="col" className="px-5 py-3">Product</th>
                                    <th scope="col" className="px-3 py-3">Quantity</th>
                                    <th scope="col" className="px-3 py-3">Billing</th>
                                    <th scope="col" className="px-3 py-3">Extra disc.</th>
                                    <th scope="col" className="px-3 py-3 text-right">Unit price</th>
                                    <th scope="col" className="px-3 py-3 text-right">Line total</th>
                                    <th scope="col" className="px-3 py-3">
                                        <span className="sr-only">Remove line</span>
                                    </th>
                                </tr>
                            </thead>
                            <tbody>
                                {lines.map((line, index) => {
                                    const isService = products.some(
                                        ({ id, isService }) => id === line.productId && isService
                                    );
                                    const pricedLine = priced?.lines[index] ?? null;
                                    const lineCurrency = priced?.currency ?? "USD";
                                    return (
                                        <tr
                                            key={index}
                                            className="border-b border-sd-border last:border-b-0"
                                        >
                                            <td className="px-5 py-3 flex">
                                                <InlineSelect
                                                    aria-label={`Product for line ${index + 1}`}
                                                    value={line.productId}
                                                    onChange={(productId) =>
                                                        setLine(index, { productId })
                                                    }
                                                    options={products.map(({ id, name }) => ({
                                                        value: id,
                                                        label: name,
                                                    }))}
                                                    className="flex-1"
                                                />
                                            </td>
                                            <td className="px-3 py-3">
                                                <Input
                                                    type="number"
                                                    min={1}
                                                    step={1}
                                                    aria-label={`Quantity for line ${index + 1}`}
                                                    value={line.quantity}
                                                    onChange={(event) =>
                                                        setLine(index, {
                                                            quantity: Number(event.target.value),
                                                        })
                                                    }
                                                    wrapperClassName="h-control bg-white w-20"
                                                    className="py-1.5 text-xs"
                                                />
                                            </td>
                                            <td className="px-3 py-3">
                                                {isService ? (
                                                    <span className="text-dense-md text-sd-muted">
                                                        Once
                                                    </span>
                                                ) : (
                                                    <SegmentedControl
                                                        options={billingOptions}
                                                        value={line.billing}
                                                        aria-label={`Billing period for line ${index + 1}`}
                                                        onChange={(billing) =>
                                                            setLine(index, {
                                                                billing: billing as BillingPeriod,
                                                            })
                                                        }
                                                    />
                                                )}
                                            </td>
                                            <td className="px-3 py-3">
                                                <Input
                                                    type="number"
                                                    min={0}
                                                    max={100}
                                                    step={1}
                                                    aria-label={`Extra discount percent for line ${index + 1}`}
                                                    value={line.discountPercent}
                                                    onChange={(event) =>
                                                        setLine(index, {
                                                            discountPercent: Number(
                                                                event.target.value
                                                            ),
                                                        })
                                                    }
                                                    suffix={
                                                        <span className="text-xs text-sd-muted">
                                                            %
                                                        </span>
                                                    }
                                                    wrapperClassName="bg-white"
                                                    className="text-xs"
                                                />
                                            </td>
                                            <td className="px-3 py-3 text-right">
                                                {pricedLine ? (
                                                    <>
                                                        <span className="block text-dense-md font-semibold text-sd-ink">
                                                            {formatQuoteMoney(
                                                                pricedLine.unit_price,
                                                                lineCurrency
                                                            )}
                                                        </span>
                                                        {pricedLine.unit_price < pricedLine.list_price && (
                                                            <span className="block text-dense-sm text-sd-muted line-through">
                                                                {formatQuoteMoney(
                                                                    pricedLine.list_price,
                                                                    lineCurrency
                                                                )}
                                                            </span>
                                                        )}
                                                    </>
                                                ) : (
                                                    <span className="text-dense-md text-sd-muted">
                                                        —
                                                    </span>
                                                )}
                                            </td>
                                            <td className="px-3 py-3 text-right">
                                                {pricedLine ? (
                                                    <>
                                                        <span className="block text-dense-md font-bold text-sd-ink">
                                                            {formatQuoteMoney(
                                                                pricedLine.line_total,
                                                                lineCurrency
                                                            )}
                                                        </span>
                                                        <span className="block text-dense-sm text-sd-muted">
                                                            {pricedLine.isService ? "once" : "per year"}
                                                        </span>
                                                    </>
                                                ) : (
                                                    <span className="text-dense-md text-sd-muted">
                                                        —
                                                    </span>
                                                )}
                                            </td>
                                            <td className="px-3 py-3">
                                                <button
                                                    type="button"
                                                    onClick={() => removeLine(index)}
                                                    disabled={lines.length === 1}
                                                    aria-label={`Remove line ${index + 1}`}
                                                    className="rounded p-1 text-sd-muted transition-colors hover:text-sd-danger disabled:opacity-30"
                                                >
                                                    <X className="size-4" aria-hidden="true" />
                                                </button>
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>

                    <div className="flex flex-col gap-4 border-t border-sd-border px-5 py-4 md:flex-row md:items-end md:justify-between">
                        <Button
                            variant="link"
                            className="self-start px-0"
                            onClick={() => setLines((previous) => [...previous, newLine()])}
                        >
                            <Plus className={ICON} /> Add line
                        </Button>

                        <div
                            aria-busy={isPricing}
                            className={cn(
                                "flex flex-col items-end gap-1 transition-opacity",
                                isPricing && "opacity-50"
                            )}
                        >
                            {priced && priced.one_off_total > 0 && (
                                <p className="text-dense-sm text-sd-muted">
                                    {formatQuoteMoney(priced.annual_total, priced.currency)} a year ·{" "}
                                    {formatQuoteMoney(priced.one_off_total, priced.currency)} once
                                </p>
                            )}
                            <p className="text-lg font-bold text-sd-ink">
                                First year{" "}
                                {priced ? formatQuoteMoney(priced.total, priced.currency) : "—"}
                            </p>
                            <p className="text-dense-sm text-sd-muted">Excluding VAT</p>
                        </div>

                        <Button
                            variant="primary"
                            loading={isSaving}
                            disabled={!canSave}
                            title={blockedReason}
                            onClick={() => void save()}
                        >
                            Save quote
                        </Button>
                    </div>
                </section>

            </div>
        </div>
    );
}
