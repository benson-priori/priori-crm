import { X } from "lucide-react";
import { useId, type ReactNode, type SubmitEvent } from "react";

import { Button, IconButton } from "@/components/ui/Button";
import type { ButtonVariant } from "@/components/ui/button-class";
import { Modal } from "@/components/ui/Modal";
import { cn } from "@/lib/cn";

interface DialogProps {
  title: string;
  /** Asked for by the close button, Escape and a click outside. */
  onClose: () => void;
  children?: ReactNode;
  /** Buttons at the bottom, the main one last. */
  footer?: ReactNode;
  wide?: boolean;
  /** When given, the content is a form and this submits it. */
  onSubmit?: (event: SubmitEvent<HTMLFormElement>) => void;
  /** Something is being saved, so it cannot be closed now. */
  busy?: boolean;
}

// Not the close button, where the browser would start.
const START =
  "[data-body] :is(input, select, textarea):enabled, footer button:enabled";

/**
 * A modal dialog. Render it to open it and stop rendering it to close it.
 *
 * Focus starts in the first field, or on the first button at the bottom,
 * which is the one that changes nothing.
 */
export function Dialog({
  title,
  onClose,
  children,
  footer,
  wide = false,
  onSubmit,
  busy = false,
}: DialogProps) {
  const titleId = useId();

  const close = () => {
    if (!busy) onClose();
  };

  const content = (
    <>
      <header className="flex items-center justify-between gap-3 border-b border-line px-5.5 py-4">
        <h2 id={titleId} className="text-lg">
          {title}
        </h2>
        <IconButton
          icon={X}
          label="Close"
          size="sm"
          onClick={close}
          disabled={busy}
        />
      </header>
      {children && (
        <div
          data-body
          className="flex flex-col gap-4 overflow-y-auto px-5.5 py-5"
        >
          {children}
        </div>
      )}
      {footer && (
        <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5.5 py-3.5">
          {footer}
        </footer>
      )}
    </>
  );

  return (
    <Modal
      aria-labelledby={titleId}
      startAt={START}
      onClose={close}
      className={cn(
        "m-auto w-full animate-fade overflow-visible bg-transparent text-text max-md:mb-3",
        "max-w-[min(var(--dialog-width),calc(100vw-1.5rem))]",
        wide ? "[--dialog-width:40rem]" : "[--dialog-width:32.5rem]"
      )}
    >
      {onSubmit ? (
        <form noValidate onSubmit={onSubmit} className={PANEL}>
          {content}
        </form>
      ) : (
        <div className={PANEL}>{content}</div>
      )}
    </Modal>
  );
}

const PANEL =
  "flex max-h-[calc(100dvh-2.5rem)] flex-col rounded-modal bg-surface shadow-float";

/** The two buttons most dialogs end with. */
export function DialogActions({
  confirmLabel,
  cancelLabel = "Cancel",
  onCancel,
  onConfirm,
  pending = false,
  variant = "primary",
}: {
  confirmLabel: string;
  cancelLabel?: string | undefined;
  onCancel: () => void;
  /** Left out in a form, where the button submits it. */
  onConfirm?: () => void;
  pending?: boolean;
  variant?: ButtonVariant;
}) {
  return (
    <>
      <Button onClick={onCancel} disabled={pending}>
        {cancelLabel}
      </Button>
      <Button
        variant={variant}
        type={onConfirm ? "button" : "submit"}
        onClick={onConfirm}
        pending={pending}
      >
        {confirmLabel}
      </Button>
    </>
  );
}
