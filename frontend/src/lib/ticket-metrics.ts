import type {
  Ticket,
  TicketPriority,
  TicketSource,
  TicketStatus,
} from '@/types/api';

export interface TicketMetrics {
  isComplete: boolean;
  loaded: number;
  total: number;
  byStatus: Record<TicketStatus, number>;
  byPriority: Record<TicketPriority, number>;
  bySource: Record<TicketSource, number>;
}

const STATUSES: TicketStatus[] = [
  'open',
  'in_progress',
  'waiting',
  'resolved',
  'closed',
];
const PRIORITIES: TicketPriority[] = ['low', 'medium', 'high', 'urgent'];
const SOURCES: TicketSource[] = ['website', 'email', 'telegram', 'manual'];

function emptyCounts<T extends string>(keys: T[]): Record<T, number> {
  return Object.fromEntries(keys.map((key) => [key, 0])) as Record<T, number>;
}

export function summarizeTickets(
  tickets: Ticket[],
  total: number,
): TicketMetrics {
  const byStatus = emptyCounts(STATUSES);
  const byPriority = emptyCounts(PRIORITIES);
  const bySource = emptyCounts(SOURCES);

  for (const ticket of tickets) {
    byStatus[ticket.status] += 1;
    byPriority[ticket.priority] += 1;
    bySource[ticket.source] += 1;
  }

  return {
    isComplete: tickets.length >= total,
    loaded: tickets.length,
    total,
    byStatus,
    byPriority,
    bySource,
  };
}
