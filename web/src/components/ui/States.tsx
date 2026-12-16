/** What a screen shows when there is nothing to show: loading, empty, failed. */
import { CircleAlert, Inbox, RotateCw, SearchX, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { Resource } from "@/hooks/useResource";
import { ApiError, errorMessage } from "@/lib/errors";

export function LoadingState({ label = "Loading" }: { label?: string }) {
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 px-6 py-14 text-sm text-muted"
    >
      <Spinner size={16} />
      {label}…
    </div>
  );
}

interface MessageProps {
  title: string;
  message?: ReactNode;
  action?: ReactNode;
}

function Message({
  icon: Icon,
  title,
  message,
  action,
}: MessageProps & { icon: LucideIcon }) {
  return (
    <div className="flex flex-col items-center px-6 py-10 text-center">
      <Icon size={22} aria-hidden className="mb-3 text-subtle" />
      <h3 className="text-md">{title}</h3>
      {message && (
        <p className="mt-1 max-w-105 text-sm text-muted">{message}</p>
      )}
      {action && <div className="mt-4 flex flex-wrap gap-2">{action}</div>}
    </div>
  );
}

export function EmptyState({
  icon = Inbox,
  ...props
}: MessageProps & { icon?: LucideIcon }) {
  return <Message icon={icon} {...props} />;
}

export function ErrorState({
  title = "This could not be loaded",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div role="alert">
      <Message
        icon={CircleAlert}
        title={title}
        message={message}
        action={
          onRetry && (
            <Button icon={RotateCw} onClick={onRetry}>
              Try again
            </Button>
          )
        }
      />
    </div>
  );
}

/** A form's own error, above its buttons. Shows nothing without a message. */
export function FormError({ message }: { message: string | undefined }) {
  if (!message) return null;
  return (
    <p
      role="alert"
      className="flex items-start gap-2 rounded-button bg-bad-bg px-3 py-2.5 text-sm text-bad"
    >
      <CircleAlert size={14} aria-hidden className="mt-0.5 shrink-0" />
      {message}
    </p>
  );
}

/**
 * The states of a `useResource`, so a page only describes its data.
 * What was loaded stays on screen if loading it again fails.
 */
export function ResourceView<T>({
  resource,
  children,
}: {
  resource: Resource<T>;
  children: (data: T) => ReactNode;
}) {
  const { data, error, reload } = resource;
  if (data !== undefined) return children(data);
  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        icon={SearchX}
        title="Not found"
        message="It may have been deleted, or it belongs to another organisation."
      />
    );
  }
  if (error) {
    return <ErrorState message={errorMessage(error)} onRetry={reload} />;
  }
  return <LoadingState />;
}
