import { useState } from "react";

import { FileButtons } from "@/components/documents/FileButtons";
import { PrintDialog } from "@/components/documents/PrintDialog";
import { useAction } from "@/hooks/useAction";
import type { Query } from "@/lib/query";
import { downloadFile } from "@/services/files";
import type { ReportPath } from "@/services/reports";

/** Excel, print and PDF of the report on the screen. */
export function ReportFiles({
  path,
  query,
  title,
  disabled,
}: {
  path: ReportPath;
  query: Query;
  title: string;
  disabled: boolean;
}) {
  const { busy, act } = useAction();
  const [printing, setPrinting] = useState(false);
  const pdf = { path: `${path}/pdf`, query };
  return (
    <>
      <FileButtons
        disabled={disabled}
        busy={busy}
        onExcel={() =>
          void act(
            "excel",
            () => downloadFile({ path: `${path}/export`, query }, `${title}.xlsx`),
            ""
          )
        }
        onPrint={() => setPrinting(true)}
        onPdf={() =>
          void act("pdf", () => downloadFile(pdf, `${title}.pdf`), "")
        }
      />
      {printing && (
        <PrintDialog at={pdf} title={title} onClose={() => setPrinting(false)} />
      )}
    </>
  );
}
