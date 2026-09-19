import {
    BarChart2,
    ClipboardList,
    DollarSign,
    FileText,
    Package,
    Receipt,
    ReceiptText,
    ShoppingCart,
    Store,
    Target,
    Users
} from "lucide-react";
import type { ComponentType, SVGProps } from "react";

import Invoice from "@/assets/icons/invoice-uxwing.svg?react";
import CompaniesIcon from "@/assets/icons/sales-desk/companies.svg?react";
import DeskDashboardIcon from "@/assets/icons/sales-desk/dashboard.svg?react";
import FuturePipelineIcon from "@/assets/icons/sales-desk/future-pipeline.svg?react";
import OnboardingIcon from "@/assets/icons/sales-desk/onboarding.svg?react";
import PipelineIcon from "@/assets/icons/sales-desk/pipeline.svg?react";
import DeskQuotesIcon from "@/assets/icons/sales-desk/quotes.svg?react";
import Briefcase from "@/assets/icons/sell-svgrepo-com 1.svg?react";
import Home from "@/assets/icons/send2.svg?react";

/** Root of the Sales Desk module, and the entry point from the main rail. */
export const SALES_DESK_ROOT = "/sales-desk";

export type NavIcon = ComponentType<
    SVGProps<SVGSVGElement> & {
        size?: number | string;
    }
>;

export type NavChild = {
    path: string;
    label: string;
    icon?: NavIcon;
    /** Module entitlement key gating this entry (absent = always visible). */
    moduleKey?: string;
    /**
     * Key into the server-driven nav badge counts (issue #45's notifications
     * endpoint). Items with a badgeKey render a 16px brand count badge when
     * the sidebar receives a positive count, and stay hidden until then.
     *
     * The Sales Desk's counts arrive keyed by path instead, so the sidebar
     * falls back to `path` when this is absent (see `useSalesDeskBadges`).
     */
    badgeKey?: string;
    /**
     * Match the path exactly instead of by prefix. Only a subtree's index
     * route needs this: without it "/sales-desk" would read as active on
     * every screen inside the desk.
     */
    end?: boolean;
}

export type NavItem =
    | {
        path: string;
        label: string;
        icon?: NavIcon;
        moduleKey?: string;
        children?: never;
        /**
         * Marks a leaf that navigates out of this shell rather than expanding
         * in place. The sidebar gives it a right chevron, so it reads as "goes
         * somewhere" next to the groups whose down chevron means "opens here".
         */
        leavesShell?: boolean;
        /**
         * Match the path exactly instead of by prefix — see `NavChild.end`.
         */
        end?: boolean;
    }
    | { label: string; icon?: NavIcon; children: NavChild[]; path?: never; moduleKey?: never }

export const navItems: NavItem[] = [
    {
        label: "Dashboard",
        icon: Home,
        path: "/dashboard",
    },

    {
        label: "Income / Sales",
        icon: Briefcase,
        children: [
            { label: "Customers", path: "/customers", icon: Users, moduleKey: "customers" },
            { label: "Quotes", path: "/quotes", icon: FileText, moduleKey: "quotes" },
            { label: "Invoices", path: "/invoices", icon: Invoice, moduleKey: "invoices" },
        ],
    },

    {
        label: "Purchases",
        icon: ShoppingCart,
        children: [
            { label: "Vendors", path: "/vendors", icon: Store, moduleKey: "vendors" },
            { label: "Expenses", path: "/expenses", icon: Receipt, moduleKey: "expenses" },
            {
                label: "Purchase Orders",
                path: "/purchase-orders",
                icon: ClipboardList,
                moduleKey: "purchase_orders",
            },
        ],
    },

    {
        label: "Statements",
        icon: ReceiptText,
        children: [
            {
                label: "Income Statement",
                path: "/income-statement",
                icon: FileText,
                moduleKey: "statements",
            },
            {
                label: "Cashflow",
                path: "/cashflow",
                icon: DollarSign,
                moduleKey: "statements",
            },
        ],
    },

    {
        label: "Reports",
        icon: BarChart2,
        children: [
            { label: "Sales Report", path: "/reports/sales", icon: FileText, moduleKey: "reports" },
            { label: "Purchases Report", path: "/reports/purchases", icon: Receipt, moduleKey: "reports" },
            { label: "Tax Report", path: "/reports/taxes", icon: ReceiptText, moduleKey: "reports" },
        ],
    },

    /*
     * The Sales Desk is a module, not a section: following this link leaves
     * the Business Central shell for the desk's own layout and sidebar
     * (components/layout/sales-desk-layout.tsx), so it has no children here.
     */
    {
        label: "Sales Desk",
        icon: Target,
        path: "/sales-desk",
        moduleKey: "sales_desk",
        leavesShell: true,
    },
];

/**
 * Sales Desk navigation.
 *
 * The desk is its own shell, but it is the same piece of furniture: it renders
 * through `Sidebar` with this tree instead of `navItems`, so collapsing,
 * badges and the active pill behave identically on both sides.
 *
 * These entries were a separate flat list (`sales-desk-nav-items.tsx`) back
 * when the desk had a sidebar of its own. Their counts arrive keyed by path,
 * so they carry no badgeKey.
 */
export const salesDeskNavItems: NavItem[] = [
    { label: "Dashboard", path: SALES_DESK_ROOT, icon: DeskDashboardIcon, end: true },
    {
        label: "Pipeline",
        path: `${SALES_DESK_ROOT}/pipeline`,
        icon: PipelineIcon,
        moduleKey: "deals",
    },
    { label: "Companies", path: `${SALES_DESK_ROOT}/companies`, icon: CompaniesIcon },
    {
        label: "Future pipeline",
        path: `${SALES_DESK_ROOT}/future-pipeline`,
        icon: FuturePipelineIcon,
        moduleKey: "nurture",
    },
    {
        label: "Quotes & pricing",
        path: `${SALES_DESK_ROOT}/quotes`,
        icon: DeskQuotesIcon,
        moduleKey: "quotes",
    },
    {
        label: "Products",
        path: `${SALES_DESK_ROOT}/products`,
        icon: Package,
        moduleKey: "products",
    },
    {
        label: "Onboarding",
        path: `${SALES_DESK_ROOT}/onboarding`,
        icon: OnboardingIcon,
        moduleKey: "onboarding",
    },
];

/** Which shell the sidebar is rendering for. */
export type NavSource = "main" | "sales-desk";

const NAV_TREES: Record<NavSource, NavItem[]> = {
    main: navItems,
    "sales-desk": salesDeskNavItems,
};

/**
 * Filter the nav tree by the per-owner module entitlement map.
 *
 * Entries without a moduleKey are always visible; a null/undefined map
 * (bootstrap still loading, or older API) shows everything (fail-open,
 * mirroring the backend's missing-row-=-enabled default). Groups whose
 * children are ALL hidden disappear entirely.
 */
export function visibleNavItems(
    enabledModules: Record<string, boolean> | null | undefined,
    source: NavSource = "main"
): NavItem[] {
    const isEnabled = (moduleKey?: string) =>
        !moduleKey || !enabledModules || enabledModules[moduleKey] !== false;

    const result: NavItem[] = [];
    for (const item of NAV_TREES[source]) {
        if (!item.children) {
            if (isEnabled(item.moduleKey)) {
                result.push(item);
            }
            continue;
        }
        const children = item.children.filter((child) =>
            isEnabled(child.moduleKey)
        );
        if (children.length > 0) {
            result.push({ ...item, children });
        }
    }
    return result;
}
