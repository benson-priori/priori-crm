import { FullPage } from "@/components/layout/FullPage";
import { PageTitle } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";

/**
 * Something broke while showing a page, or its code could not be loaded,
 * which also happens to a tab left open over a release. Loading the app
 * again is the answer to both. The details are not for the screen.
 */
export function CrashPage() {
  return (
    <FullPage>
      <PageTitle>Something went wrong</PageTitle>
      <ErrorState
        title="This page could not be shown"
        message="Load it again. If it keeps happening, tell your administrator."
        onRetry={() => window.location.reload()}
      />
    </FullPage>
  );
}
