import { Plus } from "lucide-react";
import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type Ref,
} from "react";

import type { ControlProps } from "@/components/ui/Field";
import { Input } from "@/components/ui/Inputs";
import { useDebounced } from "@/hooks/useDebounced";
import { useResource } from "@/hooks/useResource";
import { cn } from "@/lib/cn";
import { errorMessage } from "@/lib/errors";

export interface Choice {
  id: string;
  label: string;
  /** A second, quieter line. */
  detail?: string | undefined;
}

type Labelled = Partial<ControlProps> & {
  "aria-label"?: string;
  placeholder?: string | undefined;
  disabled?: boolean | undefined;
};

interface SuggestProps<T extends Choice> {
  control: Labelled;
  text: string;
  onText: (text: string) => void;
  onPick: (choice: T) => void;
  onBlur?: (() => void) | undefined;
  inputRef?: Ref<HTMLInputElement> | undefined;
  /** What is searched: the same key is the same list. */
  source: string;
  load: (search: string, signal: AbortSignal) => Promise<readonly T[]>;
  /** What to search for, when that is not the text in the field. */
  search?: string;
  /** Said when nothing matches. Left out, the list just does not open. */
  none?: string;
  /** A last entry that starts something, such as adding a customer. */
  extra?: { label: string; onSelect: () => void } | undefined;
  selectedId?: string | undefined;
}

const GAP = 4;
const EDGE = 8;

/** A list below a field, on top of dialogs and scrolling tables alike. */
function place(list: HTMLElement, input: HTMLElement) {
  const at = input.getBoundingClientRect();
  list.style.width = `${at.width}px`;
  list.style.left = `${at.left}px`;
  const below = at.bottom + GAP;
  const above = at.top - GAP - list.offsetHeight;
  const fits = below + list.offsetHeight <= window.innerHeight - EDGE;
  list.style.top = `${fits || above < EDGE ? below : above}px`;
}

/**
 * A text field that suggests records from the API while someone types. The
 * arrow keys move through them, Enter takes one, Escape closes the list.
 */
export function Suggest<T extends Choice>({
  control,
  text,
  onText,
  onPick,
  onBlur,
  inputRef,
  source,
  load,
  search = text,
  none,
  extra,
  selectedId,
}: SuggestProps<T>) {
  const id = useId();
  const input = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(-1);

  const wanted = useDebounced(search.trim(), 200);
  const found = useResource(open ? `${source}?${wanted}` : null, (signal) =>
    load(wanted, signal)
  );
  const choices = found.data ?? [];
  const count = choices.length + (extra ? 1 : 0);
  const status = found.error
    ? errorMessage(found.error)
    : found.loading
      ? "Searching…"
      : choices.length === 0
        ? none
        : undefined;
  const shown = open && (count > 0 || status !== undefined);

  useLayoutEffect(() => {
    const menu = list.current;
    if (!shown || !menu) return;
    menu.showPopover();
    return () => menu.hidePopover();
  }, [shown]);
  useLayoutEffect(() => {
    if (!shown) return;
    const follow = () => {
      if (list.current && input.current) place(list.current, input.current);
    };
    follow();
    window.addEventListener("scroll", follow, true);
    window.addEventListener("resize", follow);
    return () => {
      window.removeEventListener("scroll", follow, true);
      window.removeEventListener("resize", follow);
    };
  }, [shown, choices.length, status]);
  useEffect(() => {
    if (at >= 0) {
      list.current?.querySelector("[aria-selected=true]")?.scrollIntoView({
        block: "nearest",
      });
    }
  }, [at]);

  const close = () => {
    setOpen(false);
    setAt(-1);
  };
  const take = (index: number) => {
    const choice = choices[index];
    close();
    if (choice) onPick(choice);
    else if (index === choices.length) extra?.onSelect();
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) return setOpen(true);
      if (count === 0) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      setAt(at < 0 && step < 0 ? count - 1 : (at + step + count) % count);
    } else if (event.key === "Enter" && open && at >= 0) {
      // Not the form's own Enter.
      event.preventDefault();
      take(at);
    } else if (event.key === "Escape" && open) {
      // A dialog around the field stays open.
      event.preventDefault();
      event.stopPropagation();
      close();
    }
  };

  const option = (index: number, selected: boolean) => ({
    id: `${id}-${index}`,
    role: "option",
    "aria-selected": index === at,
    onMouseDown: (event: { preventDefault: () => void }) =>
      event.preventDefault(),
    onMouseMove: () => setAt(index),
    onClick: () => take(index),
    className: cn(
      "cursor-pointer rounded-lg px-2.5 py-2 text-sm",
      index === at && "bg-hover",
      selected ? "font-medium text-accent" : "text-head"
    ),
  });

  return (
    <div ref={input} className="min-w-0">
      <Input
        {...control}
        ref={inputRef}
        role="combobox"
        autoComplete="off"
        aria-autocomplete="list"
        aria-expanded={shown}
        aria-controls={`${id}-list`}
        aria-activedescendant={at >= 0 ? `${id}-${at}` : undefined}
        value={text}
        onChange={(event) => {
          onText(event.target.value);
          setAt(-1);
          setOpen(true);
        }}
        onClick={() => setOpen(true)}
        onKeyDown={onKeyDown}
        onBlur={() => {
          close();
          onBlur?.();
        }}
      />
      <div
        ref={list}
        popover="manual"
        className="fixed inset-auto m-0 max-h-72 overflow-y-auto rounded-panel border border-line bg-surface p-1.5 text-text shadow-float"
      >
        {status && (
          <p role="status" className="px-2.5 py-2 text-sm text-muted">
            {status}
          </p>
        )}
        <div
          role="listbox"
          id={`${id}-list`}
          aria-label={control["aria-label"] ?? "Suggestions"}
        >
          {choices.map((choice, index) => (
            <div key={choice.id} {...option(index, choice.id === selectedId)}>
              <span className="block truncate">{choice.label}</span>
              {choice.detail && (
                <span className="block truncate text-xs font-normal text-muted">
                  {choice.detail}
                </span>
              )}
            </div>
          ))}
          {extra && (
            <div {...option(choices.length, false)}>
              <span className="flex items-center gap-2 font-medium text-accent">
                <Plus size={14} aria-hidden />
                {extra.label}
              </span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * Choose one record by searching for it. What is typed is only a search: the
 * field goes back to the chosen record when it is left.
 */
export function Picker<T extends Choice>({
  selected,
  onSelect,
  ...props
}: Omit<
  SuggestProps<T>,
  "text" | "onText" | "onPick" | "search" | "selectedId"
> & {
  selected: Choice | undefined;
  onSelect: (choice: T) => void;
}) {
  const [typed, setTyped] = useState<string>();
  return (
    <Suggest
      {...props}
      text={typed ?? selected?.label ?? ""}
      search={typed ?? ""}
      selectedId={selected?.id}
      onText={setTyped}
      onPick={(choice) => {
        setTyped(undefined);
        onSelect(choice);
      }}
      onBlur={() => {
        setTyped(undefined);
        props.onBlur?.();
      }}
    />
  );
}
