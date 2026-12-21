/** @vitest-environment jsdom */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { ClassificationSummary } from '@/components/classification/classification-summary';
import type { Classification, ResponseDraft } from '@/types/api';

const mocks = vi.hoisted(() => ({
  generateDraft: vi.fn(),
  toastSuccess: vi.fn(),
  toastError: vi.fn(),
}));

vi.mock('@/api/drafts.api', () => ({
  draftsApi: { generate: mocks.generateDraft },
}));

vi.mock('sonner', () => ({
  toast: {
    success: mocks.toastSuccess,
    error: mocks.toastError,
  },
}));

const classification: Classification = {
  id: 21,
  ticket_id: 84,
  intent: 'order_status',
  category: 'shipping',
  sentiment: 'neutral',
  urgency: 'medium',
  priority: 'medium',
  confidence: 0.91,
  extracted_entities: [],
  reasoning_summary: 'The customer is asking about an order.',
  suggested_action: 'Check the order status.',
  model_name: 'test-model',
  prompt_version: 'test-v1',
  created_at: '2026-01-01T00:00:00Z',
};

const draft: ResponseDraft = {
  id: 93,
  ticket_id: classification.ticket_id,
  response_text: 'Your order is being reviewed.',
  status: 'pending_approval',
  answerable: true,
  sources: [],
  generated_at: '2026-01-01T00:00:00Z',
  approved_at: null,
  rejected_at: null,
  rejection_reason: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function renderSummary() {
  return render(
    <MemoryRouter>
      <ClassificationSummary classification={classification} />
    </MemoryRouter>,
  );
}

describe('ClassificationSummary response draft action', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(cleanup);

  it('generates only on click, uses the selected ticket, and links to approvals', async () => {
    let resolveGeneration: (response: { data: ResponseDraft }) => void =
      () => undefined;
    mocks.generateDraft.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveGeneration = resolve;
        }),
    );

    renderSummary();

    expect(mocks.generateDraft).not.toHaveBeenCalled();
    const button = screen.getByRole('button', {
      name: 'Generate Response Draft',
    });
    fireEvent.click(button);
    expect(mocks.generateDraft).toHaveBeenCalledTimes(1);
    expect(mocks.generateDraft).toHaveBeenCalledWith(classification.ticket_id);
    expect(button.getAttribute('disabled')).not.toBeNull();
    expect(button.textContent).toContain('Generating draft…');

    fireEvent.click(button);
    expect(mocks.generateDraft).toHaveBeenCalledTimes(1);

    resolveGeneration({ data: draft });
    await waitFor(() => {
      expect(mocks.toastSuccess).toHaveBeenCalledWith(
        'Response draft #93 generated and saved for human review.',
      );
    });
    expect(
      screen.getByRole('link', { name: 'Response Approvals' }).getAttribute('href'),
    ).toBe('/approvals');
  });

  it('shows a safe API error without exposing exception details', async () => {
    mocks.generateDraft.mockRejectedValue(
      new Error('private provider details'),
    );

    renderSummary();
    fireEvent.click(
      screen.getByRole('button', { name: 'Generate Response Draft' }),
    );

    await waitFor(() => {
      expect(mocks.toastError).toHaveBeenCalledWith(
        'The response draft could not be generated.',
      );
    });
    expect(mocks.toastError).not.toHaveBeenCalledWith(
      'private provider details',
    );
    expect(
      screen.queryByRole('link', { name: 'Response Approvals' }),
    ).toBeNull();
  });
});
