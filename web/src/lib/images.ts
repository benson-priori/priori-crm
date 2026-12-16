/**
 * Images people upload. The API checks them too; this says what is wrong
 * before anything is sent. SVG is refused on purpose: it can carry scripts.
 */
export const IMAGE_TYPES = "image/png,image/jpeg,image/webp";

const starts = (bytes: Uint8Array, at: number, text: string) =>
  [...text].every((char, index) => bytes[at + index] === char.charCodeAt(0));

/** What the first bytes say it is, whatever the file is called. */
export function imageType(bytes: Uint8Array): string | null {
  if (starts(bytes, 0, "\x89PNG\r\n\x1a\n")) return "image/png";
  if (starts(bytes, 0, "\xff\xd8\xff")) return "image/jpeg";
  if (starts(bytes, 0, "RIFF") && starts(bytes, 8, "WEBP")) return "image/webp";
  return null;
}

/** Why this file cannot be used, or null when it can. */
export async function imageProblem(
  file: Blob,
  maxKilobytes: number
): Promise<string | null> {
  if (file.size > maxKilobytes * 1024) {
    const limit =
      maxKilobytes >= 1024 ? `${maxKilobytes / 1024} MB` : `${maxKilobytes} KB`;
    return `This image is larger than ${limit}.`;
  }
  const bytes = new Uint8Array(await file.slice(0, 12).arrayBuffer());
  return imageType(bytes) ? null : "Choose a PNG, JPEG or WebP image.";
}
