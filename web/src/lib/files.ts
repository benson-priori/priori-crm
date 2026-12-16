/** The file name in a Content-Disposition header, without any folder. */
export function responseFilename(header: string | null): string | undefined {
  if (!header) return undefined;
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header)?.[1];
  let name = /filename="?([^";]+)"?/i.exec(header)?.[1];
  if (encoded) {
    try {
      name = decodeURIComponent(encoded.replace(/^"|"$/g, ""));
    } catch {
      /* keep the plain name */
    }
  }
  return name?.split(/[\\/]/).pop()?.trim() || undefined;
}

/** Save a file the way a download link does. */
export function saveFile(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  // The browser has to start reading it first.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** One file as a form, the way every upload of the API takes it. */
export function fileBody(file: File): FormData {
  const body = new FormData();
  body.append("file", file);
  return body;
}
