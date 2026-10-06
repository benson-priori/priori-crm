import { useAuth } from "@/hooks/auth-context";
import { useOrganisation } from "@/hooks/organisation-context";
import { useOwnerProfile } from "@/hooks/owner-profile-context";
import { useEnabledModules } from "@/hooks/useModuleAccess";
import { appConfig } from "@/lib/constants";
import { cn } from "@/lib/utils";
import {
    ArrowLeft,
    ChevronDown,
    ChevronRight,
    LogOut,
    PanelLeftClose,
    PanelLeftOpen
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { savePreferences } from "@/services/settingsApi";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { Avatar } from "@/components/ui/Avatar";
import {
    visibleNavItems,
    type NavChild,
    type NavItem,
    type NavSource,
} from "./nav-items";
import {
    BADGE,
    FOOTER,
    GROUP_ACTIVE,
    ICON,
    ITEM_ACTIVE,
    ITEM_BASE,
    ITEM_IDLE,
    NAV_SCROLL,
    RAIL,
} from "./sidebar-styles";

/** localStorage key persisting the collapsed/expanded preference. */
const COLLAPSED_STORAGE_KEY = "sidebar:collapsed";

/**
 * Server-driven nav badge counts (issue #45's notifications endpoint, never
 * computed client-side). Keyed by `badgeKey` on the Business Central side and
 * by nav path on the Sales Desk side; the lookup below accepts either, so
 * neither shell has to reshape its payload to share this component.
 * Undefined/zero entries render no badge.
 */
export type NavBadgeCounts = Partial<Record<string, number>>;

interface SidebarProps {
    badgeCounts?: NavBadgeCounts;
    /**
     * Which shell this rail is serving. It selects the nav tree and the
     * brand subtitle, and gives the Sales Desk its way back out; the layout
     * is the same either way.
     */
    source?: NavSource;
}

/** Per-shell chrome. Everything not listed here is shared by both rails. */
const SHELL = {
    main: { subtitle: "Sales & Accounting", home: "/dashboard" },
    "sales-desk": { subtitle: "Sales Desk", home: "/sales-desk" },
} as const;

/** 16px brand circle, white bold 10 (e.g. Companies 2, Future pipeline 2). */
function NavCountBadge({ count }: Readonly<{ count?: number }>) {
    if (!count || count <= 0) return null;
    return <span className={BADGE}>{count}</span>;
}

function readInitialCollapsed(): boolean {
    if (typeof window === "undefined") return false;
    try {
        return window.localStorage.getItem(COLLAPSED_STORAGE_KEY) === "true";
    } catch {
        // localStorage may be unavailable (private mode / SSR) — default expanded.
        return false;
    }
}

export function Sidebar({
    badgeCounts,
    source = "main",
}: Readonly<SidebarProps>) {
    const { pathname } = useLocation();
    const navigate = useNavigate();
    const { logout, user } = useAuth();
    const { context, refresh } = useOrganisation();
    const { logoUrl: brandLogo } = useOwnerProfile();
    const brandName = context?.organisation.displayName ?? appConfig.appName;

    // Per-owner module entitlements: hide nav entries for disabled modules
    // (fail-open while the bootstrap loads). Groups whose children are all
    // hidden disappear entirely.
    const { enabledModules } = useEnabledModules();
    const navItems = useMemo(
        () => visibleNavItems(enabledModules, source),
        [enabledModules, source]
    );

    // `end` items match exactly; without it a module index like /sales-desk
    // would read as active on every screen inside that module.
    const isActive = (path: string, end?: boolean) =>
        end
            ? pathname === path
            : pathname === path || pathname.startsWith(path + "/");

    const isGroupActive = (children?: NavChild[]) =>
        children?.some((child) => isActive(child.path, child.end));

    // Counts arrive keyed by badgeKey (Business Central) or by path (the
    // Sales Desk); either way the item asks for its own count the same way.
    const badgeFor = (item: NavChild | NavItem) =>
        badgeCounts?.[("badgeKey" in item && item.badgeKey) || item.path!];

    const [manualOpen, setManualOpen] = useState<Record<string, boolean>>({});
    // The person's saved preference (My preferences) decides; the local copy
    // only covers the moment before the context has loaded.
    const savedCollapsed = context?.preferences.sidebarCollapsed;
    const [collapsed, setCollapsed] = useState<boolean>(savedCollapsed ?? readInitialCollapsed());
    const [seenSaved, setSeenSaved] = useState(savedCollapsed);
    if (savedCollapsed !== seenSaved) {
        setSeenSaved(savedCollapsed);
        if (savedCollapsed !== undefined) setCollapsed(savedCollapsed);
    }

    const toggleCollapsed = () => {
        const next = !collapsed;
        setCollapsed(next);
        void savePreferences({ sidebarCollapsed: next })
            .then(() => refresh())
            .catch(() => undefined);
    };

    // Persist the collapsed preference so it survives reloads.
    useEffect(() => {
        try {
            window.localStorage.setItem(
                COLLAPSED_STORAGE_KEY,
                collapsed ? "true" : "false"
            );
        } catch {
            // Ignore persistence failures (private mode / quota).
        }
    }, [collapsed]);

    const toggleGroup = (label: string) => {
        setManualOpen((prev) => ({
            ...prev,
            [label]: !prev[label],
        }));
    };

    return (
        // Three rows: brand, a nav that scrolls on its own, then the footer.
        // The nav is the only thing that grows, so the user card and build
        // stamp stay on screen however long the nav gets.
        <aside
            className={cn(
                RAIL,
                "py-6",
                collapsed ? "w-20 px-2" : "w-64 px-4"
            )}
        >
            {/* Logo + collapse toggle */}
            <div
                className={cn(
                    "flex shrink-0 items-center",
                    collapsed ? "justify-center" : "justify-between gap-2"
                )}
            >
                {!collapsed && (
                    <div className="flex min-w-0 items-center gap-2.5 px-1">
                        {/* The organisation's logo and display name (Settings › Branding). */}
                        <img
                            src={brandLogo ?? "/logo.svg"}
                            alt={`${brandName} logo`}
                            className={cn("h-8 shrink-0 object-contain", brandLogo ? "max-w-16" : "w-8")}
                        />
                        <div className="min-w-0 leading-tight">
                            <p className="truncate text-[13px] font-bold text-gray-900">
                                {brandName}
                            </p>
                            <p className="truncate text-[10px] text-gray-600">
                                {SHELL[source].subtitle}
                            </p>
                        </div>
                    </div>
                )}
                <button
                    type="button"
                    onClick={toggleCollapsed}
                    aria-expanded={!collapsed}
                    aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                    title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                    className="p-2 rounded-lg text-gray-600 hover:bg-white/60 transition-colors cursor-pointer shrink-0"
                >
                    {collapsed ? (
                        <PanelLeftOpen className={ICON} />
                    ) : (
                            <PanelLeftClose className={ICON} />
                    )}
                </button>
            </div>

            <nav className={cn(NAV_SCROLL, "mt-8 flex flex-col gap-2")}>
                {navItems.map((item) => {
                    const Icon = item.icon;

                    if (!item.children) {
                        return (
                            <Link
                                key={item.path}
                                to={item.path}
                                aria-label={item.label}
                                title={collapsed ? item.label : undefined}
                                className={cn(
                                    ITEM_BASE,
                                    collapsed && "justify-center px-0",
                                    !collapsed && item.leavesShell && "justify-between",
                                    isActive(item.path, item.end)
                                        ? ITEM_ACTIVE
                                        : ITEM_IDLE
                                )}
                            >
                                <div
                                    className={cn(
                                        "flex items-center",
                                        !collapsed && "gap-3"
                                    )}
                                >
                                    {Icon && <Icon className={ICON} />}
                                    {!collapsed && item.label}
                                </div>

                                {/* The desk's destinations are top-level
                                    leaves, so a leaf carries a count too. */}
                                {!collapsed && !item.leavesShell && (
                                    <NavCountBadge count={badgeFor(item)} />
                                )}

                                {/* Right chevron reads as "leaves this
                                            shell", against the groups' down
                                            chevron meaning "opens here". */}
                                {!collapsed && item.leavesShell && (
                                    <ChevronRight className={ICON} />
                                )}
                            </Link>
                        );
                    }

                    const open =
                        manualOpen[item.label] ?? isGroupActive(item.children);

                    return (
                        <div key={item.label} className="flex flex-col">
                            {/* GROUP HEADER */}
                            <button
                                type="button"
                                onClick={() => toggleGroup(item.label)}
                                aria-expanded={open}
                                aria-label={item.label}
                                title={collapsed ? item.label : undefined}
                                className={cn(
                                    ITEM_BASE,
                                    "cursor-pointer",
                                    collapsed
                                        ? "justify-center px-0"
                                        : "justify-between",
                                    isGroupActive(item.children)
                                        ? GROUP_ACTIVE
                                        : ITEM_IDLE
                                )}
                            >
                                <div
                                    className={cn(
                                        "flex items-center",
                                        !collapsed && "gap-3"
                                    )}
                                >
                                    {Icon && <Icon className={ICON} />}
                                    {!collapsed && item.label}
                                </div>

                                {!collapsed && (
                                    <ChevronDown
                                        className={cn(
                                            ICON,
                                            "transition-transform duration-200",
                                            open && "rotate-180"
                                        )}
                                    />
                                )}
                            </button>

                            {/* CHILDREN */}
                            <div
                                className={cn(
                                    "flex flex-col gap-1 mt-1 overflow-hidden transition-all duration-200",
                                    collapsed ? "pr-0" : "pr-2",
                                    open
                                        ? "max-h-96 opacity-100"
                                        : "max-h-0 opacity-0 pointer-events-none"
                                )}
                            >
                                {item.children.map((child) => {
                                    const ChildIcon = child.icon;

                                    return (
                                        <Link
                                            key={child.path}
                                            to={child.path}
                                            aria-label={child.label}
                                            title={collapsed ? child.label : undefined}
                                            className={cn(
                                                ITEM_BASE,
                                                collapsed
                                                    ? "justify-center px-1 py-2"
                                                    : "pl-6",
                                                isActive(child.path, child.end)
                                                    ? ITEM_ACTIVE
                                                    : ITEM_IDLE
                                            )}
                                        >
                                            {ChildIcon && (
                                                <ChildIcon
                                                    className={ICON}
                                                    aria-hidden="true"
                                                />
                                            )}

                                            {!collapsed && (
                                                <span className="truncate">{child.label}</span>
                                            )}

                                            {!collapsed && (
                                                <NavCountBadge
                                                    count={badgeFor(child)}
                                                />
                                            )}
                                        </Link>
                                    );
                                })}
                            </div>
                        </div>
                    );
                })}
            </nav>

            <div className="flex shrink-0 flex-col gap-1 pt-2">
                {/* Way back out of the module — without it the desk is a
                    dead end, since its tree has no Business Central entry. */}
                {source === "sales-desk" && (
                    <Link
                        to={SHELL.main.home}
                        aria-label="Back to Business Central"
                        title={collapsed ? "Back to Business Central" : undefined}
                        className={cn(
                            ITEM_BASE,
                            ITEM_IDLE,
                            collapsed && "justify-center px-0"
                        )}
                    >
                        <ArrowLeft className={ICON} aria-hidden="true" />
                        {!collapsed && "Back to Business Central"}
                    </Link>
                )}

                {!collapsed && (
                    <div className={FOOTER}>
                        {user ? (
                            <div className="flex items-center gap-2.5 px-1">
                                <Avatar
                                    name={`${user.first_name} ${user.last_name}`}
                                    size={32}
                                    color="var(--color-sd-brand)"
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
                        ) : (
                            <span className="h-8 w-8 rounded-full bg-sd-surface shrink-0" />
                        )}
                    </div>
                )}
                <button
                    type="button"
                    onClick={() => {
                        logout();
                        navigate("/login", { replace: true });
                    }}
                    aria-label="Logout"
                    title={collapsed ? "Logout" : undefined}
                    className={cn(
                        ITEM_BASE,
                        ITEM_IDLE,
                        "cursor-pointer",
                        collapsed && "justify-center px-0"
                    )}
                >
                    <LogOut className={ICON} />
                    {!collapsed && "Logout"}
                </button>
            </div>
        </aside>
    );
}
