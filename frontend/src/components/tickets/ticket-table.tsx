import { Link } from 'react-router-dom';

import { StatusBadge } from '@/components/shared/status-badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { formatDateOnly } from '@/lib/format';
import type { Ticket, TicketCategory } from '@/types/api';
import { EmptyState } from '@/components/shared/feedback';

export interface TicketClassificationSummary {
  category: TicketCategory | null;
  failed: boolean;
}

export function TicketTable({
  tickets,
  categories,
}: {
  tickets: Ticket[];
  categories?: Record<number, TicketClassificationSummary>;
}) {
  if (tickets.length === 0) {
    return (
      <EmptyState
        title="No tickets match"
        description="Try adjusting the filters or clear your search to see more tickets."
      />
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border bg-card">
      <Table>
        <TableHeader>
          <TableRow className="bg-muted/50 hover:bg-muted/50">
            <TableHead>Ticket ID</TableHead>

            <TableHead className="pl-5">Ticket</TableHead>
            <TableHead>Customer</TableHead>
            <TableHead>Category</TableHead>
            <TableHead>Priority</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Source</TableHead>
            <TableHead>Assigned</TableHead>
            <TableHead className="pr-5">Created</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {tickets.map((ticket) => {
            const classification = categories?.[ticket.id];
            return (
              <TableRow key={ticket.id}>
                <TableCell className="text-xs text-muted-foreground">
                  Ticket #{ticket.id}
                </TableCell>
                <TableCell className="max-w-[360px] pl-5">
                  <Link
                    className="group block min-w-48"
                    to={`/tickets/${ticket.id}`}
                  >
                    <span className="text-xs font-semibold text-primary">
                      {ticket.ticket_number}
                    </span>
                    <span className="mt-1 block truncate text-sm font-medium text-foreground group-hover:text-primary">
                      {ticket.subject}
                    </span>
                  </Link>
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  Customer #{ticket.customer_id}
                </TableCell>
                <TableCell>
                  {classification?.failed ? (
                    <span className="text-xs text-muted-foreground">Unavailable</span>
                  ) : classification?.category ? (
                    <StatusBadge value={classification.category} />
                  ) : (
                    <span className="text-xs text-muted-foreground">Not classified</span>
                  )}
                </TableCell>
                <TableCell>
                  <StatusBadge value={ticket.priority} />
                </TableCell>
                <TableCell>
                  <StatusBadge value={ticket.status} />
                </TableCell>
                <TableCell>
                  <StatusBadge value={ticket.source} />
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {ticket.assigned_user_id
                    ? `Staff #${ticket.assigned_user_id}`
                    : 'Unassigned'}
                </TableCell>
                <TableCell className="pr-5 text-xs text-muted-foreground">
                  {formatDateOnly(ticket.created_at)}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
