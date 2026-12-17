/** Picks one of the Sales Desk's companies, or adds a new one and picks that. */

import { useEffect, useState } from "react";

import { InlineSelect } from "@/components/ui/InlineSelect";
import { getCompanyList, type CompanyRow } from "@/services/salesDeskApi";
import { NewCompanyDialog } from "../companies/components/NewCompanyDialog";

interface CompanyPickerProps {
    id: string;
    value: string;
    onPick: (company: CompanyRow) => void;
}

/** Mount it when its dialog opens: that is when it reads the companies. */
export function CompanyPicker({ id, value, onPick }: Readonly<CompanyPickerProps>) {
    const [companies, setCompanies] = useState<CompanyRow[]>([]);
    const [failed, setFailed] = useState(false);
    const [isCreating, setIsCreating] = useState(false);

    useEffect(() => {
        let active = true;
        getCompanyList()
            .then((rows) => {
                if (active) setCompanies(rows);
            })
            .catch(() => {
                if (active) setFailed(true);
            });
        return () => {
            active = false;
        };
    }, []);

    return (
        <>
            <InlineSelect
                id={id}
                label="Company"
                placeholder="Pick a company"
                searchable
                value={value}
                onChange={(companyId) => {
                    const company = companies.find((row) => row.id === companyId);
                    if (company) onPick(company);
                }}
                onAddNew={() => setIsCreating(true)}
                addNewLabel="Add New Company"
                options={companies.map((row) => ({ value: row.id, label: row.name }))}
            />
            {failed && (
                <p role="alert" className="pt-1 text-sm text-red-600">
                    Could not load the companies list.
                </p>
            )}
            <NewCompanyDialog
                isOpen={isCreating}
                onClose={() => setIsCreating(false)}
                onCreated={(created) => {
                    setCompanies((previous) => [created, ...previous]);
                    onPick(created);
                    setIsCreating(false);
                }}
            />
        </>
    );
}
