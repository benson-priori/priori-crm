import { DocumentEditor } from "@/components/documents/DocumentEditor";
import { usePreselectedCustomer } from "@/hooks/use-preselected-party";
import { useQuoteForm } from "@/hooks/use-quote-form";
import { useNavigate } from "react-router-dom";

export default function AddQuotePage() {
    const { handleSave, isLoading, error } = useQuoteForm();
    const navigate = useNavigate();
    const initialData = usePreselectedCustomer();

    return (
        <>
            {error && (
                <div className="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
                    {error}
                </div>
            )}
            <DocumentEditor
                key={initialData?.customerId ?? "new"}
                type="quote"
                initialData={initialData}
                onSave={handleSave}
                isLoading={isLoading}
                onPreview={() => navigate("/quote/preview")}
            />
        </>
    );
}