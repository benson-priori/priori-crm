/**
 * OrganisationModal
 *
 * Create an organisation (with the person who will administer it) or edit
 * the details the platform API lets an operator change: name and slug.
 * Suspending and reactivating are separate, confirmed actions on the list.
 *
 * Server messages are put back on the fields they belong to: 422s by field
 * path, and the 409s ("slug taken", "email cannot join") by what they name.
 */

import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { Label } from "@/components/ui/Label";
import { applyFieldErrors } from "@/hooks/useSettingsSection";
import { ApiError } from "@/lib/api";
import {
    createPlatformOwner,
    updatePlatformOwner,
    type PlatformOwnerSummary,
} from "@/services/platformApi";
import {
    organisationCreateSchema,
    organisationEditSchema,
    type OrganisationCreateData,
} from "@/validations/organisationSchema";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, type Path } from "react-hook-form";

interface OrganisationModalProps {
    isOpen: boolean;
    onClose: () => void;
    /** Editing this organisation when set; creating a new one when not. */
    organisation?: PlatformOwnerSummary | null;
    onSaved: () => void;
}

type FormData = Partial<OrganisationCreateData> &
    Pick<OrganisationCreateData, "name" | "slug">;

const FIELDS: ReadonlyArray<Path<FormData>> = [
    "name",
    "slug",
    "adminEmail",
    "adminFirstName",
    "adminLastName",
];

function OrganisationForm({
    organisation,
    onClose,
    onSaved,
}: Readonly<Omit<OrganisationModalProps, "isOpen">>) {
    const editing = Boolean(organisation);
    const [formError, setFormError] = useState<string | null>(null);

    const {
        register,
        handleSubmit,
        setError,
        formState: { errors, isSubmitting },
    } = useForm<FormData>({
        resolver: zodResolver(
            editing ? organisationEditSchema : organisationCreateSchema
        ) as never,
        defaultValues: {
            name: organisation?.fullName ?? "",
            slug: organisation?.slug ?? "",
            adminEmail: "",
            adminFirstName: "",
            adminLastName: "",
        },
    });

    const onSubmit = async (values: FormData) => {
        setFormError(null);
        try {
            if (organisation) {
                await updatePlatformOwner(organisation.id, {
                    name: values.name,
                    slug: values.slug,
                });
            } else {
                await createPlatformOwner(values as OrganisationCreateData);
            }
            onSaved();
            onClose();
        } catch (err) {
            if (err instanceof ApiError && err.status === 409) {
                const message = err.message;
                const field: Path<FormData> | null = /slug/i.test(message)
                    ? "slug"
                    : /email|account|member/i.test(message) && !editing
                      ? "adminEmail"
                      : null;
                if (field) {
                    setError(field, { type: "server", message });
                    return;
                }
                setFormError(message);
                return;
            }
            setFormError(applyFieldErrors(err, setError, FIELDS) || null);
        }
    };

    return (
        <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4">
            {formError && (
                <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                    {formError}
                </div>
            )}

            <div className="flex flex-col gap-2">
                <Label htmlFor="org-name">Organisation name</Label>
                <Input
                    id="org-name"
                    {...register("name")}
                    placeholder="Acme Kenya Ltd"
                    error={errors.name?.message}
                />
            </div>

            <div className="flex flex-col gap-2">
                <Label htmlFor="org-slug">Slug</Label>
                <Input
                    id="org-slug"
                    {...register("slug")}
                    placeholder="acme-kenya"
                    error={errors.slug?.message}
                />
                <p className="text-xs text-gray-500">
                    Used in sign-in links (?org=). Lower-case letters, digits and hyphens.
                    {editing && " Changing it breaks links that use the old slug."}
                </p>
            </div>

            {!editing && (
                <>
                    <div className="border-t border-gray-300 pt-4">
                        <p className="text-sm font-semibold text-gray-900">First admin</p>
                        <p className="text-xs text-gray-500">
                            They are emailed an invitation to this organisation.
                        </p>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div className="flex flex-col gap-2">
                            <Label htmlFor="org-admin-first">First name</Label>
                            <Input
                                id="org-admin-first"
                                {...register("adminFirstName")}
                                error={errors.adminFirstName?.message}
                            />
                        </div>
                        <div className="flex flex-col gap-2">
                            <Label htmlFor="org-admin-last">Last name</Label>
                            <Input
                                id="org-admin-last"
                                {...register("adminLastName")}
                                error={errors.adminLastName?.message}
                            />
                        </div>
                    </div>
                    <div className="flex flex-col gap-2">
                        <Label htmlFor="org-admin-email">Email</Label>
                        <Input
                            id="org-admin-email"
                            type="email"
                            {...register("adminEmail")}
                            placeholder="admin@example.com"
                            error={errors.adminEmail?.message}
                        />
                    </div>
                </>
            )}

            <div className="flex gap-3 justify-end pt-2">
                <Button type="button" variant="outline-secondary" onClick={onClose}>
                    Cancel
                </Button>
                <Button type="submit" loading={isSubmitting}>
                    {editing ? "Save changes" : "Create organisation"}
                </Button>
            </div>
        </form>
    );
}

export function OrganisationModal({
    isOpen,
    onClose,
    organisation,
    onSaved,
}: Readonly<OrganisationModalProps>) {
    return (
        <Dialog
            isOpen={isOpen}
            onClose={onClose}
            title={organisation ? "Edit Organisation" : "Add Organisation"}
        >
            {/* Dialog renders nothing while closed, so the form mounts fresh each open. */}
            <OrganisationForm
                organisation={organisation}
                onClose={onClose}
                onSaved={onSaved}
            />
        </Dialog>
    );
}
