import { Trash2, Upload } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/Button";
import { errorMessage, isCancelled } from "@/lib/errors";
import { IMAGE_TYPES, imageProblem } from "@/lib/images";
import { useToast } from "@/providers/feedback-context";

/**
 * An image that is saved as soon as it is chosen, such as a logo. The file's
 * size and real type are checked here first; SVG is never taken.
 */
export function ImagePicker({
  name,
  preview,
  present,
  maxKilobytes,
  hint,
  disabled = false,
  onUpload,
  onRemove,
}: {
  /** What it is, in a sentence: "logo". */
  name: string;
  preview: ReactNode;
  /** There is one now, so it can be replaced or removed. */
  present: boolean;
  maxKilobytes: number;
  hint?: string;
  disabled?: boolean;
  onUpload: (file: File) => Promise<void>;
  onRemove: () => Promise<void>;
}) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const run = async (action: () => Promise<void>, done: string) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      toast.success(done);
    } catch (reason) {
      if (!isCancelled(reason)) setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  const choose = async (file: File) => {
    const problem = await imageProblem(file, maxKilobytes);
    if (problem) setError(problem);
    else await run(() => onUpload(file), `The ${name} is saved.`);
  };

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
      {preview}
      <div className="flex min-w-0 flex-col gap-1.5">
        {!disabled && (
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              icon={Upload}
              pending={busy}
              onClick={() => input.current?.click()}
            >
              {present ? `Replace ${name}` : `Upload ${name}`}
            </Button>
            {present && (
              <Button
                size="sm"
                variant="ghost"
                icon={Trash2}
                disabled={busy}
                onClick={() => void run(onRemove, `The ${name} is removed.`)}
              >
                Remove
              </Button>
            )}
            <input
              ref={input}
              type="file"
              accept={IMAGE_TYPES}
              hidden
              aria-label={`Choose a ${name}`}
              onChange={(event) => {
                const file = event.target.files?.[0];
                // The same file can be chosen again after a problem.
                event.target.value = "";
                if (file) void choose(file);
              }}
            />
          </div>
        )}
        {hint && <p className="text-xs text-muted">{hint}</p>}
        {error && (
          <p role="alert" className="text-xs text-bad">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
