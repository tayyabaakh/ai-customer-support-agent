import { useCallback, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { ArrowLeft, CalendarDays, Clock3, UserRound } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';

import { getApiErrorMessage } from '@/api/client';
import { ticketsApi } from '@/api/tickets.api';
import { ClassificationPanel } from '@/components/classification/classification-panel';
import { TicketDraftsPanel } from '@/components/approvals/ticket-drafts-panel';
import {
  ErrorState,
  LoadingState,
} from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { StatusBadge } from '@/components/shared/status-badge';
import { TicketEditDialog } from '@/components/tickets/ticket-edit-dialog';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { formatDate } from '@/lib/format';
import type { Classification, Ticket } from '@/types/api';

type DetailTab = 'details' | 'classification' | 'drafts';

const TABS: { id: DetailTab; label: string }[] = [
  { id: 'details', label: 'Ticket details' },
  { id: 'classification', label: 'Classification' },
  { id: 'drafts', label: 'Response drafts' },
];

export function TicketDetailPage() {
  const { ticketId: rawTicketId } = useParams();
  const ticketId = Number(rawTicketId);
  const validId = Number.isInteger(ticketId) && ticketId > 0;
  const [ticket, setTicket] = useState<Ticket | null>(null);
  const [tab, setTab] = useState<DetailTab>('details');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const loadTicket = useCallback(async () => {
    try {
      const { data } = await ticketsApi.get(ticketId);
      setTicket(data);
      setError(null);
    } catch (requestError) {
      setError(getApiErrorMessage(requestError, 'Could not load this ticket.'));
    } finally {
      setLoading(false);
    }
  }, [ticketId]);

  useEffect(() => {
    // The loader updates state only after the asynchronous API request settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (validId) void loadTicket();
  }, [loadTicket, refreshKey, validId]);

  function refreshTicket() {
    setLoading(true);
    setError(null);
    setRefreshKey((value) => value + 1);
  }

  function onClassified(classification: Classification) {
    setTicket((current) =>
      current ? { ...current, priority: classification.priority } : current,
    );
  }

  if (!validId) {
    return <ErrorState message="The ticket ID is invalid." />;
  }
  if (loading || (ticket !== null && ticket.id !== ticketId && !error)) {
    return <LoadingState label="Loading ticket" />;
  }
  if (error || !ticket) {
    return (
      <div className="space-y-4">
        <Button asChild size="sm" variant="ghost">
          <Link to="/tickets">
            <ArrowLeft className="size-4" />
            Back to tickets
          </Link>
        </Button>
        <ErrorState
          message={error ?? 'Ticket not found.'}
          onRetry={refreshTicket}
        />
      </div>
    );
  }

  return (
    <section>
      <Button asChild className="mb-4 -ml-2" size="sm" variant="ghost">
        <Link to="/tickets">
          <ArrowLeft aria-hidden="true" className="size-4" />
          All tickets
        </Link>
      </Button>
      <PageHeader
        description={ticket.subject}
        eyebrow={ticket.ticket_number}
        title="Ticket details"
        actions={
          <TicketEditDialog
            onUpdated={setTicket}
            ticket={ticket}
          />
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <StatusBadge value={ticket.status} />
        <StatusBadge value={ticket.priority} />
        <StatusBadge value={ticket.source} />
      </div>

      <div
        aria-label="Ticket sections"
        className="mb-5 flex gap-1 overflow-x-auto border-b"
        role="tablist"
      >
        {TABS.map((item) => (
          <button
            aria-selected={tab === item.id}
            className={`shrink-0 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
              tab === item.id
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground'
            }`}
            key={item.id}
            onClick={() => setTab(item.id)}
            role="tab"
            type="button"
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === 'details' ? (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(280px,0.7fr)]">
          <Card>
            <CardHeader className="border-b pb-4">
              <CardTitle>Customer issue</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 pt-5">
              <div>
                <p className="mb-1.5 text-xs font-medium text-muted-foreground">
                  Subject
                </p>
                <p className="text-sm font-semibold">{ticket.subject}</p>
              </div>
              <div>
                <p className="mb-1.5 text-xs font-medium text-muted-foreground">
                  Description
                </p>
                <p className="rounded-lg bg-muted/40 p-4 text-sm leading-6 whitespace-pre-wrap">
                  {ticket.description}
                </p>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="border-b pb-4">
              <CardTitle>Ticket information</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 pt-5">
              <InfoRow
                icon={<UserRound className="size-4" />}
                label="Customer"
                value={`Customer #${ticket.customer_id}`}
                note="Customer profiles are not available through the staff API."
              />
              <InfoRow
                icon={<UserRound className="size-4" />}
                label="Assigned staff"
                value={
                  ticket.assigned_user_id
                    ? `Staff #${ticket.assigned_user_id}`
                    : 'Unassigned'
                }
              />
              <InfoRow
                icon={<CalendarDays className="size-4" />}
                label="Created"
                value={formatDate(ticket.created_at)}
              />
              <InfoRow
                icon={<Clock3 className="size-4" />}
                label="Last updated"
                value={formatDate(ticket.updated_at)}
              />
              <InfoRow
                icon={<Clock3 className="size-4" />}
                label="Resolved"
                value={formatDate(ticket.resolved_at)}
              />
            </CardContent>
          </Card>
        </div>
      ) : tab === 'classification' ? (
        <ClassificationPanel
          onClassified={onClassified}
          showHeader={false}
          ticketId={ticket.id}
        />
      ) : (
        <TicketDraftsPanel ticket={ticket} />
      )}
    </section>
  );
}

function InfoRow({
  icon,
  label,
  value,
  note,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  note?: string;
}) {
  return (
    <div className="flex gap-3">
      <span className="mt-0.5 text-muted-foreground">{icon}</span>
      <div className="min-w-0">
        <p className="text-xs text-muted-foreground">{label}</p>
        <p className="mt-1 text-sm font-medium">{value}</p>
        {note ? (
          <p className="mt-1 text-[11px] leading-4 text-muted-foreground">{note}</p>
        ) : null}
      </div>
    </div>
  );
}
