import { draftsApi } from '@/api/drafts.api';
import { ticketsApi } from '@/api/tickets.api';
import { mapWithConcurrency } from '@/lib/async';
import type { ResponseDraft, Ticket } from '@/types/api';

export interface ScannedDraft {
  ticket: Ticket;
  draft: ResponseDraft;
}

export interface ApprovalQueueScan {
  ticketsScanned: number;
  totalTickets: number;
  failedRequests: number;
  incompleteDraftHistory: number;
}

export async function scanRecentDrafts(
  ticketLimit = 20,
): Promise<{ items: ScannedDraft[]; scan: ApprovalQueueScan }> {
  const { data: ticketPage } = await ticketsApi.list({
    limit: ticketLimit,
    offset: 0,
  });
  const requests = await mapWithConcurrency(
    ticketPage.items,
    4,
    async (ticket) => ({
      ticket,
      page: (await draftsApi.list(ticket.id, 100, 0)).data,
    }),
  );
  const items: ScannedDraft[] = [];
  let failedRequests = 0;
  let incompleteDraftHistory = 0;

  for (const result of requests) {
    if (result.status === 'rejected') {
      failedRequests += 1;
      continue;
    }
    if (result.value.page.total > result.value.page.items.length) {
      incompleteDraftHistory += 1;
    }
    for (const draft of result.value.page.items) {
      items.push({ ticket: result.value.ticket, draft });
    }
  }

  items.sort(
    (left, right) =>
      new Date(right.draft.generated_at).getTime() -
      new Date(left.draft.generated_at).getTime(),
  );
  return {
    items,
    scan: {
      ticketsScanned: ticketPage.items.length,
      totalTickets: ticketPage.total,
      failedRequests,
      incompleteDraftHistory,
    },
  };
}
