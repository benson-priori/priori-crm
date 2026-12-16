import { CircleAlert, CircleCheck, X } from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { Dialog, DialogActions } from "@/components/ui/Dialog";
import { cn } from "@/lib/cn";
import {
  FeedbackContext,
  type ConfirmOptions,
  type Toast,
} from "@/providers/feedback-context";

interface Notice {
  id: number;
  kind: "success" | "error";
  message: string;
}

const SHOWN_MS = { success: 5000, error: 10_000 };
const MOST_SHOWN = 4;

/** The one confirmation dialog and the one list of toasts of the app. */
export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [notices, setNotices] = useState<Notice[]>([]);
  const dismiss = useCallback(
    (id: number) => setNotices((all) => all.filter((item) => item.id !== id)),
    []
  );
  const toast = useMemo<Toast>(() => {
    const show = (kind: Notice["kind"]) => (message: string) => {
      setNotices((all) => [
        ...all
          .filter((item) => item.message !== message)
          .slice(1 - MOST_SHOWN),
        { id: (all.at(-1)?.id ?? 0) + 1, kind, message },
      ]);
    };
    return { success: show("success"), error: show("error") };
  }, []);

  const [question, setQuestion] = useState<
    ConfirmOptions & { answer: (yes: boolean) => void }
  >();
  const confirm = useCallback(
    (options: ConfirmOptions) =>
      new Promise<boolean>((resolve) => {
        setQuestion((previous) => {
          previous?.answer(false);
          return { ...options, answer: resolve };
        });
      }),
    []
  );
  const answer = (yes: boolean) => {
    setQuestion(undefined);
    question?.answer(yes);
  };

  const value = useMemo(() => ({ confirm, toast }), [confirm, toast]);
  return (
    <FeedbackContext value={value}>
      {children}
      {question && (
        <Dialog
          title={question.title}
          onClose={() => answer(false)}
          footer={
            <DialogActions
              confirmLabel={question.confirmLabel}
              cancelLabel={question.cancelLabel}
              variant={question.danger ? "danger" : "primary"}
              onCancel={() => answer(false)}
              onConfirm={() => answer(true)}
            />
          }
        >
          {question.body && <p className="text-base">{question.body}</p>}
        </Dialog>
      )}
      <Toasts notices={notices} onDismiss={dismiss} />
    </FeedbackContext>
  );
}

function Toasts({
  notices,
  onDismiss,
}: {
  notices: Notice[];
  onDismiss: (id: number) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  // A popover is drawn above dialogs; showing it again keeps it on top.
  useEffect(() => {
    const box = ref.current;
    if (!box) return;
    if (box.matches(":popover-open")) box.hidePopover();
    if (notices.length > 0) box.showPopover();
  }, [notices]);

  return (
    <div
      ref={ref}
      popover="manual"
      role="region"
      aria-label="Messages"
      className="pointer-events-none fixed inset-auto end-5 bottom-5 m-0 w-95 max-w-[calc(100vw-1.5rem)] flex-col gap-2 overflow-visible bg-transparent max-md:end-3 max-md:bottom-3 open:flex"
    >
      {notices.map((notice) => (
        <ToastItem key={notice.id} notice={notice} onDismiss={onDismiss} />
      ))}
    </div>
  );
}

function ToastItem({
  notice: { id, kind, message },
  onDismiss,
}: {
  notice: Notice;
  onDismiss: (id: number) => void;
}) {
  const [held, setHeld] = useState(false);
  useEffect(() => {
    if (held) return;
    const timer = setTimeout(() => onDismiss(id), SHOWN_MS[kind]);
    return () => clearTimeout(timer);
  }, [held, id, kind, onDismiss]);

  const Icon = kind === "success" ? CircleCheck : CircleAlert;
  return (
    <div
      role={kind === "success" ? "status" : "alert"}
      // Time to read it: it waits while it is pointed at or focused.
      onMouseEnter={() => setHeld(true)}
      onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={() => setHeld(false)}
      className="pointer-events-auto flex animate-fade items-start gap-2.5 rounded-panel bg-plum-900 px-3.5 py-2.5 text-sm text-white shadow-float ring-1 ring-white/15"
    >
      <Icon
        size={14}
        aria-hidden
        className={cn(
          "mt-0.5 shrink-0",
          kind === "success" ? "text-ok-bg" : "text-accent-glow"
        )}
      />
      <span className="min-w-0 flex-1 break-words">{message}</span>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={() => onDismiss(id)}
        className="-me-1 grid size-5 shrink-0 place-items-center rounded text-plum-text hover:text-white focus-visible:outline-accent-glow"
      >
        <X size={13} aria-hidden />
      </button>
    </div>
  );
}
