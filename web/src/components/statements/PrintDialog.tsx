import { Download, Printer } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { PdfFrame } from "@/components/ui/PdfFrame";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { saveFile } from "@/lib/files";
import { getStatementPdf, type StatementAt } from "@/services/statements";

/** The PDF of a statement, to look at and print: the one that is also sent. */
export function PrintDialog({
  at,
  title,
  onClose,
}: {
  at: StatementAt;
  title: string;
  onClose: () => void;
}) {
  const pdf = useResource(`statement-pdf/${JSON.stringify(at)}`, (signal) =>
    getStatementPdf(at, signal)
  );
  const frame = useRef<HTMLIFrameElement>(null);
  const [shown, setShown] = useState(false);
  const file = pdf.data;
  return (
    <Dialog
      wide
      title={title}
      onClose={onClose}
      footer={
        file && (
          <>
            <Button
              icon={Download}
              onClick={() =>
                saveFile(file.blob, file.filename ?? "Statement.pdf")
              }
            >
              Download
            </Button>
            <Button
              icon={Printer}
              variant="primary"
              disabled={!shown}
              onClick={() => frame.current?.contentWindow?.print()}
            >
              Print
            </Button>
          </>
        )
      }
    >
      <ResourceView resource={pdf}>
        {({ blob }) => (
          <PdfFrame
            ref={frame}
            blob={blob}
            title={title}
            onShown={() => setShown(true)}
          />
        )}
      </ResourceView>
    </Dialog>
  );
}
