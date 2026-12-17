/** The rows of the income statement and the cashflow. */
import type { Schema } from "../schema.ts";

type Section = Schema<"StatementSection">;

/** What an open line has in the address: "revenue:Support", "in:<customer>". */
export const lineKey = (group: string, line: string): string =>
  `${group}:${line}`;

/** The parts of it again. A line can have a colon of its own. */
export function lineOf(key: string): { group: string; line: string } {
  const at = key.indexOf(":");
  return { group: key.slice(0, at), line: key.slice(at + 1) };
}

/** A heading with its lines, or with a word that there are none. */
export const statementLines = (
  label: string,
  group: string,
  { lines }: Section,
  good: "up" | "down"
) => [
  { kind: "heading" as const, label },
  ...(lines.length === 0
    ? [{ kind: "none" as const, label: `No ${label.toLowerCase()}` }]
    : lines.map((line) => ({
        kind: "line" as const,
        key: lineKey(group, line.key),
        label: line.label,
        figure: line,
        count: line.transaction_count,
        good,
      }))),
];

/** "42.5% margin", or nothing when there was no revenue. */
export const marginText = ({
  percent,
}: Schema<"Margin">): string | undefined =>
  percent === null || percent === undefined
    ? undefined
    : `${percent.toFixed(1)}% margin`;
