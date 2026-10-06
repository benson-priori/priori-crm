/**
 * Paint the organisation's colours and the person's display preferences onto
 * the page.
 *
 * Colours go into the existing Tailwind v4 theme variables on :root, so every
 * `bg-priori-purple`, `text-sky-blue` and their opacity variants follow
 * without touching page markup. A colour left at its default is not written,
 * so an untouched organisation renders exactly as before. Passing `null`
 * (signed out) restores the design defaults.
 */

import type { ColourSettings, UserPreferences } from "@/services/settingsApi";

const DEFAULT_COLOURS: ColourSettings = {
  primary: "#912b90",
  secondary: "#2c1a54",
  accent: "#3ab3e5",
  documentHeader: null,
  documentAccent: null,
};

const mix = (colour: string, share: number) =>
  `color-mix(in srgb, ${colour} ${share}%, white)`;

/** Theme variable -> value, for the colours that differ from the defaults. */
function colourTokens(colours: ColourSettings | null): Record<string, string | null> {
  const primary =
    colours && colours.primary !== DEFAULT_COLOURS.primary ? colours.primary : null;
  const secondary =
    colours && colours.secondary !== DEFAULT_COLOURS.secondary ? colours.secondary : null;
  const accent =
    colours && colours.accent !== DEFAULT_COLOURS.accent ? colours.accent : null;
  return {
    "--color-priori-purple": primary,
    "--color-priori-light-purple-2": primary && mix(primary, 80),
    "--color-priori-light-purple": primary && mix(primary, 40),
    "--color-purple-25": primary && mix(primary, 25),
    "--color-priori-blue": secondary,
    "--color-sky-blue-900": accent,
    "--color-sky-blue": accent,
    "--color-status-sent": accent,
  };
}

export interface Appearance {
  colours: ColourSettings | null;
  preferences: UserPreferences | null;
  title: string | null;
  locale: string | null;
  iconUrl: string | null;
}

const RTL_LANGUAGES = new Set(["ar", "fa", "he", "ur"]);

export function applyAppearance(appearance: Appearance | null): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;

  for (const [name, value] of Object.entries(colourTokens(appearance?.colours ?? null))) {
    if (value) root.style.setProperty(name, value);
    else root.style.removeProperty(name);
  }

  const prefs = appearance?.preferences;
  // Tailwind sizes in rem, so the root font size scales the whole app.
  root.style.fontSize = prefs && prefs.textSize !== 100 ? `${prefs.textSize}%` : "";
  if (prefs?.reducedMotion) root.dataset.reducedMotion = "true";
  else delete root.dataset.reducedMotion;
  if (prefs?.density === "compact") root.dataset.density = "compact";
  else delete root.dataset.density;

  const locale = appearance?.locale ?? "en";
  root.lang = locale;
  root.dir = RTL_LANGUAGES.has(locale.split("-")[0].toLowerCase()) ? "rtl" : "ltr";

  if (appearance?.title) document.title = appearance.title;
  setFavicon(appearance?.iconUrl ?? null);
}

// The favicon index.html ships with, restored when the organisation has none.
let defaultFavicon: { href: string; type: string } | null = null;

function setFavicon(url: string | null): void {
  let link = document.querySelector<HTMLLinkElement>("link[rel~='icon']");
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  defaultFavicon ??= {
    href: link.getAttribute("href") ?? "",
    type: link.getAttribute("type") ?? "",
  };
  if (url) {
    // The shipped icon is declared SVG; an uploaded one is PNG, JPEG or WebP.
    link.removeAttribute("type");
    link.href = url;
  } else {
    if (defaultFavicon.type) link.type = defaultFavicon.type;
    link.href = defaultFavicon.href;
  }
}
