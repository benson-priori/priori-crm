/** The parts every page is made of. */
import { useContext, useEffect, type ReactNode } from "react";

import { PageNameContext } from "@/components/layout/page-name-context";
import { cn } from "@/lib/cn";

const APP = "Business Central";

/** The page's name in the browser tab and the breadcrumbs. Each page has one. */
export function PageTitle({ children: name }: { children: string }) {
  const setName = useContext(PageNameContext);
  useEffect(() => {
    document.title = `${name} · ${APP}`;
    setName(name);
    return () => {
      document.title = APP;
      setName(null);
    };
  }, [name, setName]);
  return null;
}

/** The heading, a line below it, and the page's buttons. Sets the tab name too. */
export function PageHeader({
  title,
  description,
  badge,
  actions,
}: {
  title: string;
  description?: ReactNode;
  /** Beside the title, such as a status. */
  badge?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-4.5 flex flex-wrap items-center justify-between gap-x-6 gap-y-3.5">
      <PageTitle>{title}</PageTitle>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="break-words">{title}</h1>
          {badge}
        </div>
        {description && (
          <p className="mt-0.75 text-sm text-muted">{description}</p>
        )}
      </div>
      {actions && (
        <div className="flex flex-wrap items-center gap-2 max-sm:w-full max-sm:*:grow">
          {actions}
        </div>
      )}
    </div>
  );
}

export function Card({
  title,
  description,
  actions,
  children,
  className,
}: {
  title?: string;
  /** Below the title, such as what the fields are for. */
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={cn("rounded-card bg-surface px-5 py-4.5 shadow-card", className)}
    >
      {(title || actions) && (
        <div className="mb-3 flex items-center justify-between gap-3">
          <div className="min-w-0">
            {title && <h2>{title}</h2>}
            {description && (
              <p className="mt-0.5 text-sm text-muted">{description}</p>
            )}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}
