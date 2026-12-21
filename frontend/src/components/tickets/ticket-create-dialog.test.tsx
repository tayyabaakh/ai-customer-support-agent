/** @vitest-environment jsdom */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { MemoryRouter, Route, Routes, useParams } from 'react-router-dom';

import { TicketCreateDialog } from '@/components/tickets/ticket-create-dialog';
import type { Ticket } from '@/types/api';

const mocks = vi.hoisted(() => ({
  createTicket: vi.fn(),
  toastSuccess: vi.fn(),
  toastError: vi.fn(),
}));

vi.mock('@/api/tickets.api', () => ({
  ticketsApi: { create: mocks.createTicket },
}));

vi.mock('sonner', () => ({
  toast: {
    success: mocks.toastSuccess,
    error: mocks.toastError,
  },
}));

function TicketDetailMarker() {
  const { ticketId } = useParams();
  return <p>Ticket detail {ticketId}</p>;
}

describe('TicketCreateDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(cleanup);

  it('omits generated identifiers, shows the returned number, and navigates to the ticket', async () => {
    const ticket: Ticket = {
      id: 42,
      ticket_number: 'TKT-0123456789ABCDEF0123456789ABCDEF',
      customer_id: 7,
      assigned_user_id: null,
      subject: 'Order update',
      description: 'Please check the delivery status.',
      status: 'open',
      priority: 'medium',
      source: 'manual',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
      resolved_at: null,
    };
    const onCreated = vi.fn();
    mocks.createTicket.mockResolvedValue({ data: ticket });

    render(
      <MemoryRouter initialEntries={['/tickets']}>
        <Routes>
          <Route
            element={<TicketCreateDialog onCreated={onCreated} />}
            path="/tickets"
          />
          <Route element={<TicketDetailMarker />} path="/tickets/:ticketId" />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'New ticket' }));
    expect(screen.queryByLabelText('Ticket number')).toBeNull();
    expect(screen.queryByLabelText('Ticket ID')).toBeNull();

    fireEvent.change(screen.getByLabelText('Existing customer ID'), {
      target: { value: '7' },
    });
    fireEvent.change(screen.getByLabelText('Subject'), {
      target: { value: ticket.subject },
    });
    fireEvent.change(screen.getByLabelText('Description'), {
      target: { value: ticket.description },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Create ticket' }));

    await waitFor(() => {
      expect(mocks.createTicket).toHaveBeenCalledTimes(1);
    });
    const request = mocks.createTicket.mock.calls[0]?.[0];
    expect(request).toEqual({
      customer_id: 7,
      assigned_user_id: null,
      subject: ticket.subject,
      description: ticket.description,
      status: 'open',
      priority: 'medium',
      source: 'manual',
    });
    expect(request).not.toHaveProperty('id');
    expect(request).not.toHaveProperty('ticket_number');
    expect(onCreated).toHaveBeenCalledWith(ticket);
    expect(mocks.toastSuccess).toHaveBeenCalledWith(
      `Ticket ${ticket.ticket_number} created.`,
    );
    expect(await screen.findByText('Ticket detail 42')).toBeTruthy();
  });
});
