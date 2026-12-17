import { SearchX } from "lucide-react";

import { FullPage } from "@/components/layout/FullPage";
import { ButtonLink } from "@/components/ui/Button";
import { PageTitle } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

export default function NotFoundPage() {
  return (
    <FullPage>
      <PageTitle>Page not found</PageTitle>
      <h1 className="sr-only">Page not found</h1>
      <EmptyState
        icon={SearchX}
        title="There is no page here"
        message="The link may be old, or the address has a mistake in it."
        action={<ButtonLink to="/">Go to the start</ButtonLink>}
      />
    </FullPage>
  );
}
