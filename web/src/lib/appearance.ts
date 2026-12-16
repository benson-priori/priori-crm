import type { SessionContext } from "@/services/context";

const RIGHT_TO_LEFT = new Set(["ar", "fa", "he", "ur"]);

/**
 * Apply the person's display preferences to the page; null restores the
 * defaults. The organisation's colours are for its documents, never here.
 */
export function applyAppearance(context: SessionContext | null): void {
  const root = document.documentElement;
  const locale = context?.screen.locale ?? "en";
  const { textSize, density, reducedMotion } = context?.preferences ?? {};

  root.lang = locale;
  root.dir = RIGHT_TO_LEFT.has(locale.split("-")[0] ?? "") ? "rtl" : "ltr";
  // Every size is in rem, so this scales the whole app.
  root.style.fontSize = textSize && textSize !== 100 ? `${textSize}%` : "";
  root.toggleAttribute("data-reduced-motion", reducedMotion ?? false);
  if (density) root.dataset.density = density;
  else delete root.dataset.density;
}
