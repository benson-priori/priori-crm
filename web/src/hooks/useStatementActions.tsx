import { Download, FileSpreadsheet, Mail, ScrollText } from "lucide-react";
import { useState, type ReactNode } from "react";

import { EmailDialog } from "@/components/documents/EmailDialog";
import { PrintDialog } from "@/components/documents/PrintDialog";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { downloadFile } from "@/services/files";
import {
  statementExcel,
  statementPdf,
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
    void act("pdf", () => downloadFile(statementPdf(statement), "Statement.pdf"), "");
  const excel = (statement: StatementAt) =>
    void act("excel", () => downloadFile(statementExcel(statement), "Statement.xlsx"), "");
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
        <PrintDialog at={statementPdf(at)} title={title} onClose={close} />
      );
  }

  return { busy, pdf, excel, email, print, items, dialogs };
}
