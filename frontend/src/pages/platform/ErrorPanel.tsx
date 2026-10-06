import { RefreshCw, ServerOff } from "lucide-react";

import { Button } from "@/components/ui/Button";

/** Explanatory error panel with a retry action — never a blank screen. */
export function ErrorPanel({
  title,
  detail,
  onRetry,
}: Readonly<{ title: string; detail: string; onRetry: () => void }>) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-red-200 bg-red-50 px-6 py-10 text-center">
      <ServerOff size={28} className="text-red-400" aria-hidden="true" />
      <div>
        <p className="text-sm font-semibold text-red-700">{title}</p>
        <p className="mt-1 text-sm text-red-600">{detail}</p>
      </div>
      <Button
        type="button"
        variant="outline-danger"
        size="sm"
        className="text-sm"
        onClick={onRetry}
      >
        <RefreshCw size={14} aria-hidden="true" />
        Try again
      </Button>
    </div>
  );
}
