/**
 * ProductModal
 *
 * Add / edit dialog for a catalogue product, framed like `VendorModal`.
 * Edits the US dollar price; a product's kind, category and fixed prices in
 * other currencies are left as they are.
 * `Dialog` renders nothing while closed, so the form mounts fresh each open.
 */

import { ICON } from "@/components/layout/sidebar-styles";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
    createProduct,
    getProduct,
    updateProduct,
    type Product,
} from "@/services/productsApi";
import { productSchema, type ProductFormData } from "@/validations/productSchema";
import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";

interface ProductModalProps {
    isOpen: boolean;
    onClose: () => void;
    /** Editing this product when set; adding a new one when not. */
    product?: Product | null;
    onSuccess: () => void;
}

const toFormValues = (product?: Product | null): ProductFormData => ({
    name: product?.name ?? "",
    description: product?.description ?? "",
    usdPrice: product?.usd_price ?? "",
});

const FIELD_ALIASES: Record<string, keyof ProductFormData> = {
    name: "name",
    description: "description",
    usdPrice: "usdPrice",
    usd_price: "usdPrice",
};

const renderFieldError = (message?: string) =>
    message ? <p className="text-red-500 text-xs font-medium mt-1">{message}</p> : null;

function ProductForm({
    product,
    onSaved,
}: Readonly<{ product?: Product | null; onSaved: () => void }>) {
    const [version, setVersion] = useState<number | null>(product?.version ?? null);
    const [error, setError] = useState<string | null>(null);
    const [isSaving, setIsSaving] = useState(false);

    const {
        handleSubmit,
        reset,
        setError: setFieldError,
        control,
        formState: { errors },
    } = useForm<ProductFormData>({
        resolver: zodResolver(productSchema),
        defaultValues: toFormValues(product),
    });

    const handleSaveError = async (err: unknown) => {
        if (!(err instanceof ApiError)) {
            setError(err instanceof Error ? err.message : "Failed to save product");
            return;
        }
        let matched = false;
        for (const [path, message] of Object.entries(err.fieldErrors)) {
            const field = FIELD_ALIASES[path];
            if (field) {
                setFieldError(field, { type: "server", message });
                matched = true;
            }
        }
        if (matched) return;

        if (err.status === 409 && product) {
            // Someone else saved first: show their version and let the user retry.
            try {
                const latest = await getProduct(product.id);
                setVersion(latest.version);
                reset(toFormValues(latest));
                setError(
                    "This product was changed by someone else. The latest values are shown; review them and save again."
                );
                return;
            } catch {
                // Fall through to the API's own message.
            }
        }
        setError(err.message);
    };

    const onSubmit = async (data: ProductFormData) => {
        setIsSaving(true);
        setError(null);
        try {
            const payload = {
                name: data.name.trim(),
                description: data.description.trim() || null,
                usdPrice: data.usdPrice.trim(),
            };
            if (product) {
                if (version === null) throw new Error("Product version missing");
                await updateProduct(product.id, version, payload);
            } else {
                await createProduct(payload);
            }
            onSaved();
        } catch (err) {
            await handleSaveError(err);
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <>
            {error && (
                <div className="p-3 mb-4 bg-red-50 border border-red-200 rounded-lg">
                    <p className="text-red-800 text-sm">{error}</p>
                </div>
            )}

            <form onSubmit={handleSubmit(onSubmit)} className="space-y-8 px-2 pb-4">
                <div className="rounded-xl bg-white border border-gray-300 flex flex-col gap-6 p-6">
                    <div>
                        <label className="block text-sm font-semibold text-gray-900 mb-2">
                            Product Name <span className="text-red-500">*</span>
                        </label>
                        <Controller
                            name="name"
                            control={control}
                            render={({ field }) => (
                                <>
                                    <Input
                                        {...field}
                                        placeholder="Enter name"
                                        error={errors.name?.message}
                                    />
                                    {renderFieldError(errors.name?.message)}
                                </>
                            )}
                        />
                    </div>

                    <div>
                        <label className="block text-sm font-semibold text-gray-900 mb-2">
                            Description
                        </label>
                        <Controller
                            name="description"
                            control={control}
                            render={({ field }) => (
                                <>
                                    <textarea
                                        {...field}
                                        rows={1}
                                        className={cn(
                                            "flex items-center w-full py-4 px-3 gap-3 rounded-lg border bg-gray-50 transition-all min-h-[42px]",
                                            errors.description
                                                ? "border-red-300 focus-within:border-red-500 focus-within:ring-red-100"
                                                : "border-gray-300 focus-within:border-priori-purple focus-within:ring-priori-purple/10"
                                        )}
                                        placeholder="What the product includes..."
                                    />
                                    {renderFieldError(errors.description?.message)}
                                </>
                            )}
                        />
                    </div>

                    <div>
                        <label className="block text-sm font-semibold text-gray-900 mb-2">
                            {product?.kind === "service"
                                ? "Price per unit (USD)"
                                : "Monthly price per seat (USD)"}{" "}
                            <span className="text-red-500">*</span>
                        </label>
                        <Controller
                            name="usdPrice"
                            control={control}
                            render={({ field }) => (
                                <>
                                    <Input
                                        {...field}
                                        inputMode="decimal"
                                        placeholder="0.00"
                                        error={errors.usdPrice?.message}
                                    />
                                    {renderFieldError(errors.usdPrice?.message)}
                                </>
                            )}
                        />
                    </div>

                    <div className="flex gap-3 pt-4">
                        <Button type="submit" variant="primary" disabled={isSaving} className="flex-1">
                            <CheckCircle className={ICON} /> {isSaving ? "Saving..." : "Save Product"}
                        </Button>
                    </div>
                </div>
            </form>
        </>
    );
}

export function ProductModal({ isOpen, onClose, product, onSuccess }: Readonly<ProductModalProps>) {
    return (
        <Dialog
            isOpen={isOpen}
            onClose={onClose}
            title={product ? "Edit Product" : "Add Product"}
            size="lg"
        >
            <ProductForm
                product={product}
                onSaved={() => {
                    onSuccess();
                    onClose();
                }}
            />
        </Dialog>
    );
}
