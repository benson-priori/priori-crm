/** The first and the last day someone chooses for a report or a statement. */
const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** A day in an address, or empty when it is not one. */
export function dayIn(address: URLSearchParams, name: string): string {
  const value = address.get(name) ?? "";
  return DAY.test(value) ? value : "";
}

/** The last day of the month that starts on `first`. */
export function monthEnd(first: string): string {
  const [year = 0, month = 1] = first.split("-").map(Number);
  return new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
}

/** Why two days cannot be used yet, or null when they can. */
export function daysProblem(
  from: string,
  to: string,
  today: string
): string | null {
  // A year that is still being typed is a year such as 0020.
  if (from < "1900" || to < "1900") return "Enter the first and the last day.";
  if (from > to) return "The first day must be on or before the last day.";
  return to > today ? "The last day cannot be after today." : null;
}
