/**
 * Join class names, leaving out the falsy ones.
 *
 * Classes are not merged: two that set the same property both stay. So a
 * component keeps its look in variants, and `className` is for placing it
 * (margin, width, grid) only.
 */
export function cn(
  ...classes: (string | false | null | undefined)[]
): string {
  return classes.filter(Boolean).join(" ");
}
