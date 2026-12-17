import { useMemo, type Ref } from "react";

import { useObjectUrl } from "@/hooks/useObjectUrl";

/**
 * A PDF from the API, shown by the browser's own viewer.
 *
 * A blob address has this app's origin, so anything but a PDF must never be
 * opened from one: the type is fixed here whatever the answer said.
 */
export function PdfFrame({
  blob,
  title,
  ref,
  onShown,
}: {
  blob: Blob;
  title: string;
  /** The frame itself, to print what is in it. */
  ref?: Ref<HTMLIFrameElement>;
  onShown?: () => void;
}) {
  const pdf = useMemo(() => new Blob([blob], { type: "application/pdf" }), [blob]);
  const url = useObjectUrl(pdf);
  return (
    <iframe
      ref={ref}
      title={title}
      src={url}
      onLoad={url ? onShown : undefined}
      className="h-[75dvh] w-full rounded-card border border-line bg-surface"
    />
  );
}
