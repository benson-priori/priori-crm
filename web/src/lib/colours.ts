/** Colours for documents. White text is printed on them, so they must be dark enough. */
import { z } from "zod";

const HEX = /^#[0-9a-f]{6}$/i;

export const isHexColour = (value: string): boolean => HEX.test(value.trim());

/** WCAG contrast against white, from 1 (white) to 21 (black). */
export function contrastWithWhite(hex: string): number {
  const channel = (start: number) => {
    const value = Number.parseInt(hex.slice(start, start + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  const luminance = 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
  return 1.05 / (luminance + 0.05);
}

/** The same rule as `_text_bearing_colour` in the API, which decides. */
export const documentColour = z
  .string()
  .trim()
  .toLowerCase()
  .regex(HEX, "Use a six-digit colour such as #912b90.")
  .refine((value) => !HEX.test(value) || contrastWithWhite(value) >= 4.5, {
    message: "This is too light for white text. Choose a darker shade.",
  });

/** The design's pairs. Three accents are a little darker than in the design, so white text is readable on them. */
export const DOCUMENT_COLOUR_PAIRS = [
  { name: "Priori", primary: "#4a1468", accent: "#c0359e" },
  { name: "Navy and violet", primary: "#0a2e57", accent: "#ac3de1" },
  { name: "Forest", primary: "#14532d", accent: "#af6005" },
  { name: "Ocean", primary: "#0c4a6e", accent: "#0b8281" },
  { name: "Charcoal", primary: "#1f2937", accent: "#e11d48" },
] as const;
