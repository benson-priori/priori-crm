import { Link } from "react-router-dom";

import { Avatar } from "@/components/ui/Avatar";
import { Card } from "@/components/ui/Page";

/** Who a document is for, with a way to their page when there is one to open. */
export function PartyCard({
  title,
  to,
  name,
  code,
  email,
  phone,
  square,
  statement,
}: {
  title: string;
  to?: string | undefined;
  name: string;
  code?: string | null | undefined;
  email?: string | null | undefined;
  phone?: string | null | undefined;
  /** A company rather than a person. */
  square: boolean;
  /** The page of their statement, when there is one to open. */
  statement?: string | undefined;
}) {
  return (
    <Card title={title}>
      <div className="flex items-start gap-3 text-sm">
        <Avatar name={name} square={square} />
        <div className="min-w-0">
          <p className="font-medium break-words text-head">
            {to ? (
              <Link to={to} className="hover:text-accent">
                {name}
              </Link>
            ) : (
              name
            )}
          </p>
          {[code, email, phone].map(
            (line) =>
              line && (
                <p key={line} className="break-words text-muted">
                  {line}
                </p>
              )
          )}
          {statement && (
            <Link
              to={statement}
              className="mt-1.5 inline-block text-accent hover:underline"
            >
              View statement
            </Link>
          )}
        </div>
      </div>
    </Card>
  );
}
