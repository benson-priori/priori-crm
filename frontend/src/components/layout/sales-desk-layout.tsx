/**
 * Sales Desk shell.
 *
 * A sibling of `DefaultLayout` rather than a nesting of it: the Sales Desk
 * is its own module with its own rail and a compact 64px header, so it swaps
 * the whole chrome instead of adding a nav group to the Business Central
 * sidebar. Both shells sit under the same `RequireAuth` guard.
 *
 * The header title is read from the matched route's `handle.header.title`,
 * the same convention `DefaultLayout` uses, so route definitions stay uniform
 * across the two shells.
 */

import { Bell, ChevronDown, HelpCircle, LogOut, Settings } from "lucide-react";
import { Outlet, useMatches, useNavigate, type UIMatch } from "react-router-dom";

import { Avatar } from "@/components/ui/Avatar";
import { useAuth, useCanEditOwner } from "@/hooks/auth-context";
import { useSalesDeskBadges } from "@/hooks/useSalesDeskBadges";
import type { RouteHandle } from "@/lib/types";
import { Dropdown, type DropdownItem } from "../ui/Dropdown";
import { SalesDeskSidebar } from "./sales-desk-sidebar";
import { ICON } from "./sidebar-styles";

function SalesDeskHeader({
    title,
    description,
    notificationCount = 0,
}: Readonly<{ title: string; description?: string; notificationCount?: number }>) {
    const { user, logout } = useAuth();
    const navigate = useNavigate()

    const canEditOwner = useCanEditOwner();

    const profileItems: DropdownItem[] = [
        ...(canEditOwner
            ? [
                {
                    key: "settings",
                    label: "Settings",
                    icon: <Settings className={ICON} />,
                    onClick: () => navigate("/settings"),
                },
            ]
            : []),
        {
            key: "help",
            label: "Help",
            icon: <HelpCircle className={ICON} />,
            onClick: () => navigate("/help"),
        },
        {
            key: "logout",
            label: "Logout",
            icon: <LogOut className={ICON} />,
            onClick: () => {
                logout();
                navigate("/login", { replace: true });
            },
        },
    ];


    return (
        <header className="flex min-h-16 shrink-0 items-center justify-between gap-4 border-b border-sd-border bg-sd-card px-6 py-3">
            {/*
             * The page name and its description live here, as they do in every
             * other module. Screens do not repeat them in their own content.
             */}
            <div className="min-w-0">
                <h1 className="truncate text-[20px] leading-7.5 font-bold text-sd-ink">{title}</h1>
                {description && (
                    <p className="truncate text-[12px] leading-4.5 text-sd-muted">{description}</p>
                )}
            </div>

            {/*
             * No global search here. Each screen searches its own records, so
             * a second box in the chrome would either duplicate that or do
             * nothing.
             */}
            <div className="flex items-center gap-3">
                <button
                    type="button"
                    aria-label={
                        notificationCount > 0
                            ? `Notifications (${notificationCount})`
                            : "Notifications"
                    }
                    className="relative flex size-8 items-center justify-center rounded-full border border-sd-border bg-sd-surface text-sd-muted transition-colors hover:text-sd-ink"
                >
                    <Bell className="size-3.5" aria-hidden="true" />
                    {/*
                     * The count is the server's notifications total (#45) —
                     * always the sum of the sidebar badge groups, so the bell
                     * and the badges can never disagree.
                     */}
                    {notificationCount > 0 && (
                        <span className="absolute -top-1 -right-1 flex size-4 items-center justify-center rounded-full bg-sd-brand text-dense-xs font-bold text-white">
                            {notificationCount}
                        </span>
                    )}
                </button>

                {/* <Avatar name={fullName} size={32} color="var(--color-sd-brand)" /> */}
                <Dropdown
                    className="ml-1"
                    panelClassName="min-w-56 flex flex-col gap-1"
                    items={profileItems}
                    trigger={
                        <span className="flex items-center gap-2 rounded-full p-1 pr-2 hover:bg-black/5 transition-colors">
                            {user ? (
                                <Avatar
                                    name={`${user.first_name} ${user.last_name}`}
                                    size={32}
                                    color="var(--color-sd-brand)"
                                />
                            ) : (
                                <span className="h-8 w-8 rounded-full bg-sd-surface shrink-0" />
                            )}
                            <ChevronDown size={24} className="text-gray-500 shrink-0" />
                        </span>
                    }
                    header={
                        user && (
                            <div className="flex items-center gap-2.5 px-3 py-2.5 border-b border-gray-100">
                                <Avatar
                                    name={`${user.first_name} ${user.last_name}`}
                                    size={32}
                                    color="var(--color-priori-purple)"
                                />
                                <div className="min-w-0 leading-tight">
                                    <p className="truncate text-xs font-semibold text-gray-900">
                                        {user.first_name} {user.last_name}
                                    </p>
                                    <p className="truncate text-dense-xs text-gray-600 capitalize">
                                        {user.role}
                                    </p>
                                </div>
                            </div>
                        )
                    }
                />
            </div>
        </header>
    );
}

export default function SalesDeskLayout() {
    const matches = useMatches() as UIMatch<unknown, RouteHandle>[];

    const header = [...matches].reverse().find((m) => m.handle?.header)?.handle?.header;
    const title = header?.title ?? "Sales Desk";

    /*
     * One notifications read feeds both the sidebar badges and the header
     * bell (#45: the bell total is the sum of the badge groups). Fetching
     * them separately is exactly how the two could drift apart.
     */
    const { badges, notificationTotal } = useSalesDeskBadges();

    /*
     * `sales-desk` scopes the module's control metrics and interaction
     * feedback (see index.css). The shared components keep their own sizing
     * everywhere else in the app.
     */
    return (
        <div className="sales-desk flex h-screen w-full overflow-hidden bg-gray-100">
            <SalesDeskSidebar badges={badges} />
            <div className="flex min-w-0 flex-1 flex-col">
                <SalesDeskHeader
                    title={title}
                    description={header?.description}
                    notificationCount={notificationTotal}
                />
                {/*
                 * `relative` so absolutely positioned descendants (the
                 * visually-hidden inputs behind styled checkboxes, say) resolve
                 * against this scroller rather than the document, which would
                 * otherwise let them stretch the page and scroll the shell.
                 */}
                <main className="relative flex-1 overflow-auto p-6">
                    <Outlet />
                </main>
            </div>
        </div>
    );
}
