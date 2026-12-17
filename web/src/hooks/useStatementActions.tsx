import { Download, FileSpreadsheet, Mail, ScrollText } from "lucide-react";
import { useState, type ReactNode } from "react";

import { EmailDialog } from "@/components/documents/EmailDialog";
import { PrintDialog } from "@/components/statements/PrintDialog";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import {
  downloadStatementExcel,
  downloadStatementPdf,
  type StatementAt,
} from "@/services/statements";

/** A statement to do something with. Without a query, the last 12 months. */
export interface ActionStatement extends StatementAt {
  /** Whose account it is. */
  name: string;
  canEmail: boolean;
  /** What to know before it is emailed. */
  warning?: string | undefined;
}

/**
 * Everything that can be done with a statement, for the menu of a customer or
 * vendor and for the statement itself. Render `dialogs` once on the page.
 */
export function useStatementActions() {
  const { busy, act } = useAction();
  const [open, setOpen] = useState<{
    what: "email" | "print";
    statement: ActionStatement;
  }>();
  const close = () => setOpen(undefined);

  const pdf = (statement: StatementAt) =>
    void act("pdf", () => downloadStatementPdf(statement), "");
  const excel = (statement: StatementAt) =>
    void act("excel", () => downloadStatementExcel(statement), "");
  const email = (statement: ActionStatement) =>
    setOpen({ what: "email", statement });
  const print = (statement: ActionStatement) =>
    setOpen({ what: "print", statement });

  /** For a menu. `page` is where the statement itself is. */
  const items = (page: string, statement: ActionStatement): MenuItems => [
    { label: "View statement", icon: ScrollText, to: page },
    {
      label: "Download statement (PDF)",
      icon: Download,
      onSelect: () => pdf(statement),
    },
    {
      label: "Export statement (Excel)",
      icon: FileSpreadsheet,
      onSelect: () => excel(statement),
    },
    statement.canEmail && {
      label: "Email statement",
      icon: Mail,
      onSelect: () => email(statement),
    },
  ];

  let dialogs: ReactNode = null;
  if (open) {
    const { name, path, query, warning } = open.statement;
    const at = { path, query };
    const title = `${name}’s statement`;
    dialogs =
      open.what === "email" ? (
        <EmailDialog
          at={at}
          reference={title}
          note={warning}
          onClose={close}
          onSent={close}
        />
      ) : (
        <PrintDialog at={at} title={title} onClose={close} />
      );
  }

  return { busy, pdf, excel, email, print, items, dialogs };
}
