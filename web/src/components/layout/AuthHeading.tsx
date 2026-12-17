import type { ReactNode } from "react";

import { PageTitle } from "@/components/ui/Page";

export function AuthHeading({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <header className="mb-5">
      <PageTitle>{title}</PageTitle>
      <h1>{title}</h1>
      {children && <p className="mt-1 text-base text-muted">{children}</p>}
    </header>
  );
}
