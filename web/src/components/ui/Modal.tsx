import {
  useLayoutEffect,
  useRef,
  type ComponentProps,
  type ReactNode,
} from "react";

/**
 * The browser's own modal `<dialog>`, without a look: Dialog and the menu on
 * phones are made from it. It is open for as long as it is rendered. The
 * page behind cannot be reached, and focus goes back to where it was.
 */
export function Modal({
  onClose,
  startAt,
  children,
  ...props
}: {
  /** Asked for by Escape and by a click outside the content. */
  onClose: () => void;
  /** Selector of where focus starts, when not on the first control. */
  startAt?: string;
  children: ReactNode;
} & Pick<
  ComponentProps<"dialog">,
  "className" | "aria-label" | "aria-labelledby"
>) {
  const ref = useRef<HTMLDialogElement>(null);

  useLayoutEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    dialog.showModal();
    if (startAt) dialog.querySelector<HTMLElement>(startAt)?.focus();
    return () => dialog.close();
  }, [startAt]);

  return (
    <dialog
      ref={ref}
      {...props}
      onKeyDown={(event) => {
        // Chrome closes on a second Escape even when `cancel` is refused.
        if (event.key !== "Escape" || event.defaultPrevented) return;
        event.preventDefault();
        event.stopPropagation();
        onClose();
      }}
      onCancel={(event) => {
        // Other ways to dismiss, such as Back on Android.
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => {
        // The dialog itself is only hit outside its content.
        if (event.target === event.currentTarget) onClose();
      }}
    >
      {children}
    </dialog>
  );
}
