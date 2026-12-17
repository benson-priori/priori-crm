import { FullPage } from "@/components/layout/FullPage";
import { ErrorState } from "@/components/ui/States";
import { startSession } from "@/lib/session";

/** The server cannot say whether this browser is signed in. */
export function SessionUnreachable() {
  return (
    <FullPage>
      <ErrorState
        title="We can't reach the server"
        message="Check your connection and try again. You are still signed in if you were before."
        onRetry={() => void startSession()}
      />
    </FullPage>
  );
}
