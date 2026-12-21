import { describe, expect, it } from 'vitest';

import { summarizeTickets } from '@/lib/ticket-metrics';
import type { Ticket } from '@/types/api';

function makeTicket(overrides: Partial<Ticket> = {}): Ticket {
  return {
    id: 1,
    ticket_number: 'TKT-0001',
    customer_id: 1,
    assigned_user_id: null,
    subject: 'Order question',
    description: 'A customer asked about an order.',
    status: 'open',
    priority: 'medium',
    source: 'website',
    created_at: '2025-01-01T00:00:00Z',
    updated_at: '2025-01-01T00:00:00Z',
    resolved_at: null,
    ...overrides,
  };
}

describe('summarizeTickets', () => {
  it('counts status, priority, and source while marking a partial page', () => {
    const metrics = summarizeTickets(
      [
        makeTicket(),
        makeTicket({
          id: 2,
          ticket_number: 'TKT-0002',
          status: 'in_progress',
          priority: 'urgent',
          source: 'email',
        }),
      ],
      4,
    );

    expect(metrics).toMatchObject({
      isComplete: false,
      loaded: 2,
      total: 4,
      byStatus: { open: 1, in_progress: 1, resolved: 0 },
      byPriority: { medium: 1, urgent: 1, low: 0 },
      bySource: { website: 1, email: 1, telegram: 0, manual: 0 },
    });
  });

  it('marks equal record count as complete and handles an empty dataset', () => {
    const complete = summarizeTickets([makeTicket()], 1);
    const empty = summarizeTickets([], 0);

    expect(complete.isComplete).toBe(true);
    expect(empty).toMatchObject({
      isComplete: true,
      loaded: 0,
      total: 0,
      byStatus: { open: 0, closed: 0 },
      byPriority: { low: 0, urgent: 0 },
      bySource: { website: 0, manual: 0 },
    });
  });
});
