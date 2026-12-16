import { useMemo } from "react";

import { useObjectUrl } from "@/hooks/useObjectUrl";

/**
 * A PDF from the API, shown by the browser's own viewer.
 *
 * A blob address has this app's origin, so anything but a PDF must never be
 * opened from one: the type is fixed here whatever the answer said.
 */
export function PdfFrame({ blob, title }: { blob: Blob; title: string }) {
  const pdf = useMemo(() => new Blob([blob], { type: "application/pdf" }), [blob]);
  const url = useObjectUrl(pdf);
  return (
    <iframe
      title={title}
      src={url}
      className="h-[75dvh] w-full rounded-card border border-line bg-surface"
    />
  );
}
