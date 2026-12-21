import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  submitWebsiteSupport,
  type WebsiteSupportSubmission,
} from '@/api/support-intake.api';

const webhookUrl = 'https://intake.example.test/webhook/website-support-intake';
const submission: WebsiteSupportSubmission = {
  submission_id: '98baf748-7a8a-4f16-a3ec-ef4fd1ded1fd',
  full_name: 'Alex Customer',
  email: 'alex@example.com',
  subject: 'Order update',
  description: 'Please help me check the status of my order.',
};
const result = {
  ticket_id: 23,
  ticket_number: 'TKT-000023',
  classification: { ticket_id: 23, intent: 'order_status' },
  draft: {
    id: 8,
    status: 'pending_approval',
    answerable: true,
    sources: [],
  },
};

describe('submitWebsiteSupport', () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubEnv('VITE_SUPPORT_WEBHOOK_URL', webhookUrl);
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it('posts the workflow contract directly without staff credentials', async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify(result), { status: 200 }),
    );

    await expect(submitWebsiteSupport(submission)).resolves.toEqual(result);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(webhookUrl);
    expect(options).toMatchObject({
      method: 'POST',
      mode: 'cors',
      credentials: 'omit',
      redirect: 'error',
      body: JSON.stringify(submission),
    });
    const headers = new Headers(options.headers);
    expect(headers.get('Content-Type')).toBe('application/json');
    expect(headers.has('Authorization')).toBe(false);
    expect(headers.has('X-N8N-Integration-Key')).toBe(false);
  });

  it('marks transient failures as retryable without exposing response details', async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ error: 'internal workflow details' }), {
        status: 503,
      }),
    );

    await expect(submitWebsiteSupport(submission)).rejects.toMatchObject({
      message: 'Support intake is temporarily unavailable. Retry this same request.',
      retryable: true,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('fails clearly when the public webhook URL is not configured', async () => {
    vi.stubEnv('VITE_SUPPORT_WEBHOOK_URL', '');

    await expect(submitWebsiteSupport(submission)).rejects.toMatchObject({
      message:
        'Support intake is not configured. Please contact support another way.',
      retryable: false,
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
