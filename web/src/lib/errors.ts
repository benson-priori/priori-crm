/** What the API refused, in words for the person using the app. */
export class ApiError extends Error {
  /** HTTP status, or 0 when the server could not be reached. */
  readonly status: number;
  /** The API's `error_code`, such as "ORGANISATION_UNAVAILABLE". */
  readonly code: string | undefined;
  /** Messages keyed by field path, for forms. */
  readonly fieldErrors: Readonly<Record<string, string>>;

  constructor(
    message: string,
    status: number,
    options: { code?: string; fieldErrors?: Record<string, string> } = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = options.code;
    this.fieldErrors = options.fieldErrors ?? {};
  }

  /** The same refusal beside a field, when the API did not name one. */
  about(field: string): ApiError {
    return new ApiError(this.message, this.status, {
      ...(this.code && { code: this.code }),
      fieldErrors: { [field]: this.message },
    });
  }
}

/**
 * The sign-in ended or moved to another person or organisation while a
 * request was on its way, so its answer must not be shown.
 */
export class SessionChangedError extends Error {
  constructor() {
    super("The session changed.");
    this.name = "SessionChangedError";
  }
}

/** True when nobody is waiting for the answer any more: show nothing. */
export function isCancelled(error: unknown): boolean {
  return (
    error instanceof SessionChangedError ||
    (error instanceof DOMException && error.name === "AbortError")
  );
}

const UNEXPECTED = "Something went wrong. Please try again.";

/** Text to show for anything that was thrown. Never internal details. */
export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : UNEXPECTED;
}

interface ErrorBody {
  error?: unknown;
  error_code?: unknown;
  details?: { field?: unknown; errors?: unknown };
}

const text = (value: unknown): string | undefined =>
  typeof value === "string" && value.trim() ? value : undefined;

/** Read an error response. Anything that is not the API's own shape is generic. */
export async function toApiError(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => null)) as ErrorBody | null;
  const summary = text(body?.error);
  const fieldErrors: Record<string, string> = {};
  const messages: string[] = [];

  const details = Array.isArray(body?.details?.errors)
    ? (body.details.errors as { field?: unknown; message?: unknown }[])
    : [];
  for (const detail of details) {
    // Some refusals name one field and explain it in the summary only.
    const message =
      text(detail?.message) ?? (details.length === 1 ? summary : undefined);
    if (!message) continue;
    messages.push(message);
    const field = text(detail.field);
    if (field) fieldErrors[field] ??= message;
  }
  const single = text(body?.details?.field);
  if (single && summary) fieldErrors[single] ??= summary;

  return new ApiError(
    messages.join(" ") || summary || UNEXPECTED,
    response.status,
    { code: text(body?.error_code), fieldErrors }
  );
}
