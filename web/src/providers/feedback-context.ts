import { createContext, useContext } from "react";

export interface ConfirmOptions {
  title: string;
  body?: string;
  confirmLabel: string;
  cancelLabel?: string;
  /** Red button, for something that cannot be undone. */
  danger?: boolean;
}

export type Confirm = (options: ConfirmOptions) => Promise<boolean>;

export interface Toast {
  success: (message: string) => void;
  error: (message: string) => void;
}

export const FeedbackContext = createContext<{
  confirm: Confirm;
  toast: Toast;
} | null>(null);

function useFeedback() {
  const value = useContext(FeedbackContext);
  if (!value) throw new Error("This needs a FeedbackProvider");
  return value;
}

/** Ask a yes or no question. Resolves to false when it is dismissed. */
export const useConfirm = (): Confirm => useFeedback().confirm;

/** Say briefly that something was done, or failed. */
export const useToast = (): Toast => useFeedback().toast;
