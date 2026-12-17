import { Download, Printer } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { PdfFrame } from "@/components/ui/PdfFrame";
import { ResourceView } from "@/components/ui/States";
import { useResource } from "@/hooks/useResource";
import { saveFile } from "@/lib/files";
import { getFile, type FileAt } from "@/services/files";

/** A PDF from the API, such as a statement or a report, to look at and print. */
export function PrintDialog({
  at,
  title,
  onClose,
}: {
  /** Where the PDF is. */
  at: FileAt;
  title: string;
  onClose: () => void;
}) {
  const pdf = useResource(`print/${JSON.stringify(at)}`, (signal) =>
    getFile(at, signal)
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
                saveFile(file.blob, file.filename ?? `${title}.pdf`)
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
