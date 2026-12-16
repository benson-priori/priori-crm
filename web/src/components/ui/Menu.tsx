import { Check, Ellipsis, type LucideIcon } from "lucide-react";
import {
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { useNavigate } from "react-router-dom";

import { buttonClass } from "@/components/ui/button-class";
import { cn } from "@/lib/cn";

interface ItemBase {
  label: string;
  /** A second, quieter line. */
  detail?: string;
  icon?: LucideIcon;
  danger?: boolean;
  disabled?: boolean;
  /** Marks the choice in use, in a menu of choices. */
  checked?: boolean;
}

export type MenuItem =
  | (ItemBase & { onSelect: () => void; to?: never })
  | (ItemBase & { to: string; onSelect?: never })
  | { separator: true }
  | { heading: string };

/** Items to show. Falsy ones are skipped, so conditions can be written inline. */
export type MenuItems = readonly (MenuItem | false | null | undefined)[];

interface MenuProps {
  /** Name of the menu, read out when it opens. */
  label: string;
  items: MenuItems;
  /** What is inside the button that opens it. */
  children: ReactNode;
  className?: string;
  /** Read out for the button when its content is only an icon. */
  buttonLabel?: string;
  align?: "start" | "end";
}

const GAP = 6;
const EDGE = 8;

/** Beside its button, on whichever side has room. */
function place(menu: HTMLElement, button: HTMLElement, align: "start" | "end") {
  const at = button.getBoundingClientRect();
  const { offsetWidth: width, offsetHeight: height } = menu;
  const alignRight = (align === "end") !== (document.dir === "rtl");
  const left = alignRight ? at.right - width : at.left;
  const below = at.bottom + GAP;
  const above = at.top - GAP - height;
  const top =
    below + height > window.innerHeight - EDGE && above >= EDGE ? above : below;
  menu.style.left = `${Math.max(EDGE, Math.min(left, window.innerWidth - width - EDGE))}px`;
  menu.style.top = `${top}px`;
}

/**
 * A button that opens a menu. Arrow keys, Home, End and typing a letter
 * move; Enter selects; Escape and Tab close it and go back to the button.
 */
export function Menu({
  label,
  items,
  children,
  className,
  buttonLabel,
  align = "start",
}: MenuProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const startAtEnd = useRef(false);
  const navigate = useNavigate();

  const entries = () => [
    ...(menu.current?.querySelectorAll<HTMLElement>("[data-item]") ?? []),
  ];
  const focusAt = (index: number) => {
    const all = entries();
    all.at(index % all.length)?.focus();
  };
  const close = () => {
    menu.current?.hidePopover();
    button.current?.focus();
  };

  const onKeyDown = (event: KeyboardEvent) => {
    const all = entries();
    const at = all.indexOf(document.activeElement as HTMLElement);
    switch (event.key) {
      case "ArrowDown":
        focusAt(at + 1);
        break;
      case "ArrowUp":
        focusAt(at <= 0 ? -1 : at - 1);
        break;
      case "Home":
        focusAt(0);
        break;
      case "End":
        focusAt(-1);
        break;
      case "Tab":
      case "Escape":
        // Handled here, so a dialog around the menu stays open.
        close();
        break;
      default: {
        if (event.key.length !== 1 || event.key === " ") return;
        if (event.ctrlKey || event.metaKey || event.altKey) return;
        const letter = event.key.toLowerCase();
        [...all.slice(at + 1), ...all.slice(0, at + 1)]
          .find((entry) =>
            entry.textContent.trim().toLowerCase().startsWith(letter)
          )
          ?.focus();
      }
    }
    event.preventDefault();
    event.stopPropagation();
  };

  const choose = (item: MenuItem) => {
    // Focus goes back first, so a dialog the item opens returns there too.
    close();
    if ("to" in item && item.to) void navigate(item.to);
    else if ("onSelect" in item) item.onSelect?.();
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        popoverTarget={id}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={buttonLabel}
        title={buttonLabel}
        className={className}
        onKeyDown={(event) => {
          if (open) return;
          if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
          event.preventDefault();
          startAtEnd.current = event.key === "ArrowUp";
          menu.current?.showPopover();
        }}
      >
        {children}
      </button>
      <div
        ref={menu}
        id={id}
        popover="auto"
        role="menu"
        tabIndex={-1}
        aria-label={label}
        onKeyDown={onKeyDown}
        onToggle={(event) => {
          const opened = event.newState === "open";
          setOpen(opened);
          if (!opened || !menu.current || !button.current) return;
          place(menu.current, button.current, align);
          focusAt(startAtEnd.current ? -1 : 0);
          startAtEnd.current = false;
        }}
        className="fixed inset-auto m-0 max-h-[calc(100dvh-1rem)] max-w-[calc(100vw-1rem)] min-w-52.5 animate-fade overflow-y-auto rounded-panel border border-line bg-surface p-1.5 text-text shadow-float"
      >
        {items.map((item, index) => {
          if (!item) return null;
          if ("separator" in item) {
            return (
              <hr key={index} role="separator" className="mx-1 my-1.5 border-line" />
            );
          }
          if ("heading" in item) {
            return (
              <div
                key={index}
                role="presentation"
                className="px-2.5 pt-1.5 pb-1 text-2xs font-semibold tracking-[0.07em] text-muted uppercase"
              >
                {item.heading}
              </div>
            );
          }
          const Icon = item.icon;
          return (
            <button
              key={index}
              type="button"
              data-item
              tabIndex={-1}
              role={item.checked === undefined ? "menuitem" : "menuitemradio"}
              aria-checked={item.checked}
              aria-disabled={item.disabled || undefined}
              onClick={() => {
                if (!item.disabled) choose(item);
              }}
              className={cn(
                "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-start text-sm focus-visible:-outline-offset-2 aria-disabled:cursor-not-allowed aria-disabled:opacity-50",
                item.danger
                  ? "text-bad hover:bg-bad-bg focus:bg-bad-bg"
                  : "text-head hover:bg-hover focus:bg-hover"
              )}
            >
              {Icon && (
                <Icon
                  size={14}
                  aria-hidden
                  className={cn("shrink-0", !item.danger && "text-muted")}
                />
              )}
              <span className="min-w-0 flex-1">
                <span className="block truncate">{item.label}</span>
                {item.detail && (
                  <span className="block truncate text-xs text-muted">
                    {item.detail}
                  </span>
                )}
              </span>
              {item.checked && (
                <Check size={14} aria-hidden className="shrink-0 text-accent" />
              )}
            </button>
          );
        })}
      </div>
    </>
  );
}

/** The `⋯` menu of a row or a page. `label` says whose, as in "Actions for INV-0005". */
export function ActionMenu({
  label,
  items,
  size = "sm",
}: {
  label: string;
  items: MenuItems;
  size?: "sm" | "md";
}) {
  return (
    <Menu
      label={label}
      buttonLabel={label}
      items={items}
      align="end"
      className={buttonClass({
        variant: size === "sm" ? "ghost" : "secondary",
        size,
        square: true,
      })}
    >
      <Ellipsis size={16} aria-hidden />
    </Menu>
  );
}
