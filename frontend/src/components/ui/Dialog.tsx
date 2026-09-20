import { SquarePen, X } from "lucide-react";
import { useEffect, type ReactNode } from "react";

import { cn } from "@/lib/utils";
import { Button } from "./Button";

interface DialogProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  icon?: ReactNode;
  description?: string;
  children?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm?: () => void;
  variant?: "default" | "danger";
  isLoading?: boolean;
  /** `sm` (default) suits confirms; `lg` gives form-bearing dialogs room. */
  size?: "sm" | "lg";
}

export function Dialog({
  isOpen,
  onClose,
  title,
  icon,
  description,
  children,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  onConfirm,
  variant = "default",
  isLoading = false,
  size = "sm",
}: DialogProps) {
  useEffect(() => {
    if (isOpen) {
      document.body.style.overflow = "hidden";
    } else {
      document.body.style.overflow = "";
    }
    return () => {
      document.body.style.overflow = "";
    };
  }, [isOpen]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div
        className="absolute inset-0 bg-black/10 backdrop-blur-sm"
        onClick={onClose}
      />
      <div
        className={cn(
          "relative w-full mx-4 rounded-2xl bg-gray-100 p-5 shadow-xl overflow-hidden max-h-[calc(100vh-8rem)] overflow-y-auto",
          size === "lg" ? "max-w-2xl" : "max-w-md",
          "animate-in fade-in zoom-in-95 duration-200"
        )}
      >
        <div className="flex items-center justify-between border-b border-gray-300 mb-4 py-3">
          <div className="flex items-center gap-2 text-gray-800">
            {icon || <SquarePen size={24} strokeWidth={1} />}
            <h3 className="text-lg font-bold">
              {title}
            </h3>
          </div>
          <button
            onClick={onClose}
            className="text-gray-500 hover:text-gray-600 transition-colors"
            aria-label="Close dialog"
          >
            <X size={20} strokeWidth={2} />
          </button>
        </div>

        <div className="flex flex-col gap-4">
          {description && (
            <p className="text-sm text-gray-800 p-4 bg-white border border-gray-200 rounded-xl">
              {description}
            </p>
          )}

          {children && <div className={onConfirm ? "mb-6" : ""}>{children}</div>}

          {onConfirm && (
            <div className="flex items-center gap-4 justify-end">
              <Button
                variant="outline-secondary"
                onClick={onClose}
              >
                {cancelLabel}
              </Button>
              <Button
                variant={variant === "danger" ? "danger" : "primary"}
                onClick={onConfirm}
                loading={isLoading}
              >
                {confirmLabel}
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
