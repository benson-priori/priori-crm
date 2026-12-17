import { Download, FileSpreadsheet, Printer } from "lucide-react";

import { Button } from "@/components/ui/Button";

/** Export, print and download what is on the screen. */
export function FileButtons({
  disabled,
  busy,
  onExcel,
  onPrint,
  onPdf,
}: {
  /** There is nothing on the screen yet. */
  disabled: boolean;
  /** "excel" or "pdf" while that file is on its way. */
  busy: string | undefined;
  onExcel: () => void;
  onPrint: () => void;
  onPdf: () => void;
}) {
  return (
    <>
      <Button
        icon={FileSpreadsheet}
        disabled={disabled}
        pending={busy === "excel"}
        onClick={onExcel}
      >
        Excel
      </Button>
      <Button icon={Printer} disabled={disabled} onClick={onPrint}>
        Print
      </Button>
      <Button
        icon={Download}
        variant="primary"
        disabled={disabled}
        pending={busy === "pdf"}
        onClick={onPdf}
      >
        Download PDF
      </Button>
    </>
  );
}
