/** @vitest-environment jsdom */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';

import { PublicSupportPage } from '@/pages/public-support-page';

const webhookUrl = 'https://intake.example.test/webhook/website-support-intake';
const submissionId = '98baf748-7a8a-4f16-a3ec-ef4fd1ded1fd';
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

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

function fillForm() {
  fireEvent.change(screen.getByLabelText(/Full name/), {
    target: { value: 'Alex Customer' },
  });
  fireEvent.change(screen.getByLabelText(/Email/), {
    target: { value: 'Alex@Example.com' },
  });
  fireEvent.change(screen.getByLabelText(/Phone/), {
    target: { value: '555-0100' },
  });
  fireEvent.change(screen.getByLabelText(/Subject/), {
    target: { value: 'Order update' },
  });
  fireEvent.change(screen.getByLabelText(/How can we help/), {
    target: { value: 'Please help me check the status of my order.' },
  });
}

describe('PublicSupportPage', () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  let randomUUIDMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn();
    randomUUIDMock = vi.fn().mockReturnValue(submissionId);
    vi.stubEnv('VITE_SUPPORT_WEBHOOK_URL', webhookUrl);
    vi.stubGlobal('fetch', fetchMock);
    vi.stubGlobal('crypto', { randomUUID: randomUUIDMock });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it('submits the exact payload once and displays the generated ticket number', async () => {
    let resolveRequest: (response: Response) => void = () => undefined;
    fetchMock.mockReturnValue(
      new Promise<Response>((resolve) => {
        resolveRequest = resolve;
      }),
    );
    render(<PublicSupportPage />);
    fillForm();
    fireEvent.click(screen.getByRole('button', { name: 'Submit request' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(JSON.parse(String(options.body))).toEqual({
      submission_id: submissionId,
      full_name: 'Alex Customer',
      email: 'alex@example.com',
      phone: '555-0100',
      subject: 'Order update',
      description: 'Please help me check the status of my order.',
    });
    expect(options.credentials).toBe('omit');
    expect(new Headers(options.headers).has('Authorization')).toBe(false);
    expect(randomUUIDMock).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole('button', { name: 'Sending…' }).hasAttribute('disabled'),
    ).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Sending…' }));
    expect(fetchMock).toHaveBeenCalledTimes(1);

    resolveRequest(jsonResponse(result));
    expect(await screen.findByText('TKT-000023')).toBeTruthy();
    expect(screen.getByText(/No response has been sent yet/)).toBeTruthy();
  });

  it('retries a transient failure with the identical payload and submission ID', async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError('CORS failure details'))
      .mockResolvedValueOnce(jsonResponse(result));
    render(<PublicSupportPage />);
    fillForm();
    fireEvent.click(screen.getByRole('button', { name: 'Submit request' }));

    const retryButton = await screen.findByRole('button', {
      name: 'Retry submission',
    });
    expect(screen.getByRole('alert').textContent).not.toContain(
      'CORS failure details',
    );
    fireEvent.click(retryButton);

    expect(await screen.findByText('TKT-000023')).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0]?.[1]?.body).toBe(
      fetchMock.mock.calls[1]?.[1]?.body,
    );
    expect(
      JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body)).submission_id,
    ).toBe(submissionId);
    expect(randomUUIDMock).toHaveBeenCalledTimes(1);
  });

  it('validates required fields and email before calling the webhook', async () => {
    render(<PublicSupportPage />);
    fireEvent.change(screen.getByLabelText(/Email/), {
      target: { value: 'not-an-email' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Submit request' }));

    expect(await screen.findByText('Enter your name.')).toBeTruthy();
    expect(screen.getByText('Enter a valid email address.')).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
