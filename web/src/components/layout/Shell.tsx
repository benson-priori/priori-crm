import { ArrowLeft, Menu as MenuIcon, X } from "lucide-react";
import {
  Suspense,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  Link,
  Outlet,
  useLocation,
  useMatches,
  useNavigation,
} from "react-router-dom";

import { OrganisationMenu } from "@/components/layout/OrganisationMenu";
import { PageNameContext } from "@/components/layout/page-name-context";
import { SidebarNav, type NavBadges } from "@/components/layout/SidebarNav";
import { UserMenu } from "@/components/layout/UserMenu";
import { IconButton } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { LoadingState } from "@/components/ui/States";
import { useFavicon } from "@/hooks/useFavicon";
import { cn } from "@/lib/cn";
import { SECTIONS, type NavGroup, type Section } from "@/lib/sections";

interface ShellProps {
  /** "Business Central" or "Sales Desk". */
  area: string;
  groups: readonly NavGroup[];
  /** A way out to the other shell. */
  back?: { to: string; label: string };
  /** For screens with boards and wide tables. */
  wide?: boolean;
  /** At the end of the bar at the top. */
  actions?: ReactNode;
  /** How many records of a section need attention, beside its name. */
  badges?: NavBadges;
}

/** The menu at the side, the bar at the top, and the page between them. */
export function Shell({
  area,
  groups,
  back,
  wide = false,
  actions,
  badges,
}: ShellProps) {
  useFavicon();
  const { key } = useLocation();
  const [name, setName] = useState<string | null>(null);
  // Open for one address only, so following a link closes it.
  const [openAt, setOpenAt] = useState<string>();

  const sidebar = (
    <>
      <OrganisationMenu area={area} />
      <SidebarNav label={area} groups={groups} badges={badges} />
      <div className="mt-auto flex flex-col gap-2 pt-4">
        {back && (
          <Link
            to={back.to}
            className="flex items-center gap-2 rounded-button px-2.5 py-2 text-sm font-medium text-plum-text hover:bg-white/6 hover:text-white focus-visible:outline-accent-glow"
          >
            <ArrowLeft size={14} aria-hidden className="rtl:rotate-180" />
            {back.label}
          </Link>
        )}
        <div className="border-t border-white/8 pt-3">
          <UserMenu />
        </div>
      </div>
    </>
  );

  return (
    <div className="grid min-h-dvh lg:grid-cols-[244px_minmax(0,1fr)]">
      <a
        href="#main"
        className="fixed start-3 top-3 z-50 -translate-y-20 rounded-button bg-surface px-3 py-2 text-sm font-medium text-accent shadow-float focus:translate-y-0"
      >
        Skip to content
      </a>
      <NavigationBar />
      <div className={cn(SIDEBAR, "sticky top-0 h-dvh max-lg:hidden")}>
        {sidebar}
      </div>
      {openAt === key && (
        <Drawer label={`${area} menu`} onClose={() => setOpenAt(undefined)}>
          {sidebar}
        </Drawer>
      )}
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-20 flex min-h-14.5 items-center gap-3 border-b border-line bg-bg/86 px-8 py-2.5 backdrop-blur-md max-lg:px-4">
          <IconButton
            icon={MenuIcon}
            label="Open menu"
            variant="secondary"
            aria-haspopup="dialog"
            className="lg:hidden"
            onClick={() => setOpenAt(key)}
          />
          <Breadcrumbs area={area} name={name} />
          {actions && <div className="ms-auto shrink-0">{actions}</div>}
        </header>
        <main
          id="main"
          tabIndex={-1}
          className={cn(
            "w-full min-w-0 flex-1 px-8 pt-6.5 pb-12 outline-none max-lg:px-5 max-lg:pt-5 max-lg:pb-8 max-md:px-3.5 max-md:pt-4",
            wide ? "max-w-370" : "max-w-340"
          )}
        >
          <PageNameContext value={setName}>
            <Suspense fallback={<LoadingState />}>
              <Outlet />
            </Suspense>
          </PageNameContext>
        </main>
      </div>
      {/* A screen reader hears where it is after following a link. */}
      <p aria-live="polite" className="sr-only">
        {name}
      </p>
    </div>
  );
}

const SIDEBAR =
  "flex flex-col overflow-y-auto bg-linear-to-b from-plum-800 to-plum-900 px-3 pt-4 pb-4 text-plum-text";

/** The menu on small screens: a modal dialog, so the page behind is out of reach. */
function Drawer({
  label,
  onClose,
  children,
}: {
  label: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  });
  useEffect(() => {
    // The window became wide enough for the menu to be there anyway.
    const wide = window.matchMedia("(min-width: 1025px)");
    const onChange = () => closeRef.current();
    wide.addEventListener("change", onChange);
    return () => wide.removeEventListener("change", onChange);
  }, []);

  return (
    <Modal
      aria-label={label}
      onClose={onClose}
      className="m-0 h-dvh max-h-none w-66 max-w-[85vw] animate-fade bg-transparent"
    >
      <div className={cn(SIDEBAR, "h-full")}>
        <IconButton
          icon={X}
          label="Close menu"
          size="sm"
          onClick={onClose}
          className="mb-1 self-end text-plum-text hover:bg-white/6! hover:text-white! focus-visible:outline-accent-glow"
        />
        {children}
      </div>
    </Modal>
  );
}

/** What a route says about itself: `handle: { section }`. */
export interface RouteHandle {
  section?: Section;
}

function Breadcrumbs({ area, name }: { area: string; name: string | null }) {
  const matches = useMatches();
  const section = matches
    .map((match) => (match.handle as RouteHandle | undefined)?.section)
    .findLast(Boolean);
  const home =
    area === SECTIONS.salesDesk.label ? SECTIONS.desk.path : SECTIONS.dashboard.path;
  const last = name && name !== section?.label ? name : null;
  return (
    <nav aria-label="Breadcrumbs" className="min-w-0">
      <ol className="flex items-center gap-1.75 overflow-hidden text-sm whitespace-nowrap text-muted [&>li+li]:before:me-1.75 [&>li+li]:before:text-subtle [&>li+li]:before:content-['/'] [&>li:last-child]:min-w-0 [&>li:last-child]:truncate">
        <li>
          <Link to={home} className="hover:text-head">
            {area}
          </Link>
        </li>
        {section && (
          <li>
            {last ? (
              <Link to={section.path} className="hover:text-head">
                {section.label}
              </Link>
            ) : (
              <span aria-current="page" className="font-medium text-head">
                {section.label}
              </span>
            )}
          </li>
        )}
        {last && (
          <li aria-current="page" className="font-medium text-head">
            {last}
          </li>
        )}
      </ol>
    </nav>
  );
}

/** A thin line at the top while the code of the next page loads. */
function NavigationBar() {
  const { state } = useNavigation();
  if (state === "idle") return null;
  return (
    <div
      role="status"
      aria-label="Loading page"
      className="fixed inset-x-0 top-0 z-50 h-0.5 animate-pulse bg-accent"
    />
  );
}
