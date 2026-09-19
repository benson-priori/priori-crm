import { useState } from "react";
import { Outlet, useLocation, useMatches, type UIMatch } from "react-router-dom";

import type { RouteHandle } from "@/lib/types";
import { useAuth } from "@/hooks/auth-context";
import { useSalesDeskBadges } from "@/hooks/useSalesDeskBadges";
import { Header } from "./header";
import { HeaderContext, type HeaderOverride } from "./header-context";
import { SALES_DESK_ROOT } from "./nav-items";
import { Sidebar } from "./sidebar";

/**
 * The one authed shell.
 *
 * The Sales Desk used to mount a shell of its own; it was the same chrome
 * with a different rail, so it now renders here. Inside /sales-desk the rail
 * swaps to the desk's nav and the badges come from the desk notifications —
 * everything else about the shell is identical either way.
 */
const DefaultLayout = () => {
    const matches = useMatches() as UIMatch<unknown, RouteHandle>[];
    const { pathname } = useLocation();
    const [override, setOverride] = useState<HeaderOverride>(null);

    const inSalesDesk =
        pathname === SALES_DESK_ROOT || pathname.startsWith(SALES_DESK_ROOT + "/");

    const current = [...matches]
        .reverse()
        .find((m) => m.handle?.header);

    const header = current?.handle?.header;
    const { user } = useAuth();

    const rawTitle = override?.title ?? header?.title ?? (inSalesDesk ? "Sales Desk" : undefined);
    const activeTitle = rawTitle?.startsWith("Welcome,")
        ? user
            ? `Welcome, ${user.first_name}`
            : rawTitle
        : rawTitle;
    const activeDescription = override !== null ? override.description : header?.description;
    const showHeader = !!activeTitle;

    // Chrome badge counts (sidebar nav badges + topbar bell) are served by
    // issue #45's notifications endpoint and must never be computed
    // client-side. Only the desk's half of that endpoint exists so far, so
    // outside /sales-desk both stay empty/zero and the badges render hidden.
    const { badges, notificationTotal } = useSalesDeskBadges(inSalesDesk);

    return (
        <HeaderContext.Provider value={{ override, setOverride }}>
            <div className="flex h-screen bg-gray-100 w-full overflow-hidden pt-2 pr-2">
                <Sidebar
                    badgeCounts={badges}
                    source={inSalesDesk ? "sales-desk" : "main"}
                />
                <div className="flex flex-col flex-1 min-w-0 border border-gray-300 bg-gray-50 p-2 pb-4 rounded-2xl">
                    {showHeader && (
                        <Header
                            title={activeTitle}
                            description={activeDescription ?? ""}
                            notificationCount={notificationTotal}
                        />
                    )}
                    <main className="flex-1 p-4 overflow-auto">
                        <Outlet />
                    </main>
                </div>
            </div>
        </HeaderContext.Provider>
    );
};

export default DefaultLayout;