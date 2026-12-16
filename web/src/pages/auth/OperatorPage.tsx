import { FullPage } from "@/components/layout/FullPage";
import { Button } from "@/components/ui/Button";
import { PageTitle } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";
import { signOut } from "@/lib/session";

/** Platform operators belong to no organisation, so no screen here is for them yet. */
export default function OperatorPage() {
  return (
    <FullPage>
      <PageTitle>Platform operator</PageTitle>
      <h1 className="sr-only">Platform operator</h1>
      <EmptyState
        title="Operator screens are not here yet"
        message="You are signed in as a platform operator. Keep using the current app to manage organisations."
        action={<Button onClick={signOut}>Sign out</Button>}
      />
    </FullPage>
  );
}
