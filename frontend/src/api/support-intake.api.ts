export interface WebsiteSupportSubmission {
  submission_id: string;
  full_name: string;
  email: string;
  phone?: string;
  subject: string;
  description: string;
}

export interface WebsiteSupportResponse {
  ticket_id: number;
  ticket_number: string;
  classification: Record<string, unknown>;
  draft: {
    id: number;
    status: string;
    answerable: boolean;
    sources: unknown[];
  };
}

export class SupportIntakeError extends Error {
  readonly retryable: boolean;

  constructor(
    message: string,
    retryable: boolean,
  ) {
    super(message);
    this.name = 'SupportIntakeError';
    this.retryable = retryable;
  }
}

export function createSubmissionId(): string {
  if (!globalThis.crypto?.randomUUID) {
    throw new SupportIntakeError(
      'Secure submission IDs are unavailable in this browser.',
      false,
    );
  }
  return globalThis.crypto.randomUUID();
}

export async function submitWebsiteSupport(
  submission: WebsiteSupportSubmission,
): Promise<WebsiteSupportResponse> {
  const endpoint = import.meta.env.VITE_SUPPORT_WEBHOOK_URL?.trim();
  if (!endpoint) {
    throw new SupportIntakeError(
      'Support intake is not configured. Please contact support another way.',
      false,
    );
  }

  let response: Response;
  try {
  response = await fetch(endpoint, {
  method: 'POST',
  mode: 'cors',
  credentials: 'omit',
  redirect: 'error',
  body: new URLSearchParams({
    submission_id: submission.submission_id,
    full_name: submission.full_name,
    email: submission.email,
    ...(submission.phone ? { phone: submission.phone } : {}),
    subject: submission.subject,
    description: submission.description,
  }),
});
  } catch {
    throw new SupportIntakeError(
      'Could not reach support intake. Retry this same request to avoid creating a duplicate.',
      true,
    );
  }

  if (!response.ok) {
    const retryable =
      response.status === 408 ||
      response.status === 429 ||
      response.status >= 500;
    throw new SupportIntakeError(
      response.status === 400 || response.status === 422
        ? 'Some information was not accepted. Review the form and try again.'
        : response.status === 409
          ? 'This request conflicts with an earlier submission. Contact support before submitting it again.'
          : retryable
            ? 'Support intake is temporarily unavailable. Retry this same request.'
            : 'Your support request could not be submitted. Please contact support.',
      retryable,
    );
  }

  let result: unknown;
  try {
    result = await response.json();
  } catch {
    throw new SupportIntakeError(
      'We could not confirm whether your request was received. Retry this same request.',
      true,
    );
  }

  if (!isWebsiteSupportResponse(result)) {
    throw new SupportIntakeError(
      'We could not confirm whether your request was received. Retry this same request.',
      true,
    );
  }

  return result;
}

function isWebsiteSupportResponse(
  value: unknown,
): value is WebsiteSupportResponse {
  if (!isRecord(value) || !isRecord(value.classification) || !isRecord(value.draft)) {
    return false;
  }

  return (
    Number.isInteger(value.ticket_id) &&
    Number(value.ticket_id) > 0 &&
    typeof value.ticket_number === 'string' &&
    Number.isInteger(value.draft.id) &&
    typeof value.draft.status === 'string' &&
    typeof value.draft.answerable === 'boolean' &&
    Array.isArray(value.draft.sources)
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
