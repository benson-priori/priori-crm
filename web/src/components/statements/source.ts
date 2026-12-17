import type { StatementData, StatementWords } from "@/lib/statements/account";
import type { StatementAt, StatementPath } from "@/services/statements";

/**
 * Whose statement it is and where it comes from. A customer and a vendor
 * each make one, and every statement component takes it.
 */
export interface StatementSource {
  path: StatementPath;
  /** The page that shows it, such as "/customers/<id>/statement". */
  page: string;
  name: string;
  words: StatementWords;
  /** Those the account can be in. With one there is nothing to choose. */
  currencies: readonly string[];
  /** The API gives only one of them at a time, the first when none is asked for. */
  oneAtATime?: boolean;
  load: (at: StatementAt, signal: AbortSignal) => Promise<StatementData>;
  /** The page of an invoice or a bill. Left out when they may not open it. */
  documentPage?: ((id: string) => string) | undefined;
  canEmail: boolean;
}
