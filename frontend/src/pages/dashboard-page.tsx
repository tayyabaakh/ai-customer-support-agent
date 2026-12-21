import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import {
  ArrowUpRight,
  ClipboardCheck,
  RefreshCw,
  Ticket,
  Timer,
  TrendingUp,
} from 'lucide-react';
import { Link } from 'react-router-dom';

import {
  scanRecentDrafts,
  type ApprovalQueueScan,
} from '@/api/approval-queue.api';
import { getApiErrorMessage } from '@/api/client';
import { ticketsApi } from '@/api/tickets.api';
import { TicketDistributionCharts } from '@/components/dashboard/ticket-distribution-charts';
import { ErrorState, LoadingState } from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { StatusBadge } from '@/components/shared/status-badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { summarizeTickets } from '@/lib/ticket-metrics';
import { formatDateOnly } from '@/lib/format';
import type { TicketPage } from '@/types/api';

const DASHBOARD_TICKET_LIMIT = 100;
const APPROVAL_TICKET_SCAN_LIMIT = 10;

export function DashboardPage() {
  const [ticketPage, setTicketPage] = useState<TicketPage | null>(null);
  const [pendingDraftCount, setPendingDraftCount] = useState<number | null>(null);
  const [approvalScan, setApprovalScan] = useState<ApprovalQueueScan | null>(
    null,
  );
  const [approvalError, setApprovalError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const loadOverview = useCallback(async () => {
    const [ticketsResult, draftsResult] = await Promise.allSettled([
      ticketsApi.list({ limit: DASHBOARD_TICKET_LIMIT, offset: 0 }),
      scanRecentDrafts(APPROVAL_TICKET_SCAN_LIMIT),
    ]);
    setError(null);
    if (ticketsResult.status === 'fulfilled') {
      setTicketPage(ticketsResult.value.data);
    } else {
      setError(
        getApiErrorMessage(
          ticketsResult.reason,
          'Could not load the ticket overview.',
        ),
      );
    }
    if (draftsResult.status === 'fulfilled') {
      setPendingDraftCount(
        draftsResult.value.items.filter(
          (item) => item.draft.status === 'pending_approval',
        ).length,
      );
      setApprovalScan(draftsResult.value.scan);
      setApprovalError(false);
    } else {
      setPendingDraftCount(null);
      setApprovalScan(null);
      setApprovalError(true);
    }
    setLoading(false);
  }, []);

  function refreshOverview() {
    setLoading(true);
    setError(null);
    setRefreshKey((value) => value + 1);
  }

  useEffect(() => {
    // The loader updates state only after both asynchronous requests settle.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadOverview();
  }, [loadOverview, refreshKey]);

  const metrics = useMemo(
    () =>
      ticketPage
        ? summarizeTickets(ticketPage.items, ticketPage.total)
        : null,
    [ticketPage],
  );

  if (loading && !ticketPage) {
    return <LoadingState label="Loading support overview" />;
  }
  if (error && !ticketPage) {
    return (
      <ErrorState
        message={error}
        onRetry={() => setRefreshKey((value) => value + 1)}
      />
    );
  }
  if (!ticketPage || !metrics) return null;

  const scopeLabel = metrics.isComplete
    ? 'All tickets'
    : `Latest ${metrics.loaded} tickets`;

  return (
    <section>
      <PageHeader
        description="A clear view of current support work and AI-assisted review."
        eyebrow="Your workspace"
        title="Overview"
        actions={
          <Button
            disabled={loading}
            onClick={refreshOverview}
            variant="outline"
          >
            <RefreshCw className={`size-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        }
      />

      {error ? (
        <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Ticket metrics are refreshed with a partial response: {error}
        </p>
      ) : null}

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          icon={<Ticket className="size-4" />}
          label="Total tickets"
          value={ticketPage.total.toLocaleString()}
          detail="Reported by the ticket API"
          tone="blue"
        />
        <MetricCard
          icon={<Timer className="size-4" />}
          label={`Open · ${scopeLabel}`}
          value={metrics.byStatus.open.toLocaleString()}
          detail={
            metrics.isComplete
              ? 'Complete ticket set'
              : 'Status count from retrieved page'
          }
          tone="amber"
        />
        <MetricCard
          icon={<TrendingUp className="size-4" />}
          label={`High / urgent · ${scopeLabel}`}
          value={(
            metrics.byPriority.high + metrics.byPriority.urgent
          ).toLocaleString()}
          detail={
            metrics.isComplete
              ? 'Complete ticket set'
              : 'Priority count from retrieved page'
          }
          tone="violet"
        />
        <MetricCard
          icon={<ClipboardCheck className="size-4" />}
          label="Pending drafts"
          value={pendingDraftCount?.toLocaleString() ?? '—'}
          detail={
            approvalError
              ? 'Could not scan recent ticket drafts'
              : `Scanned latest ${approvalScan?.ticketsScanned ?? APPROVAL_TICKET_SCAN_LIMIT} tickets`
          }
          tone="green"
          link="/approvals"
        />
      </div>

      {ticketPage.total > ticketPage.items.length ? (
        <p className="mb-5 rounded-lg border border-blue-100 bg-blue-50/60 px-3 py-2 text-xs leading-5 text-blue-900">
          Charts and status/priority counts describe the latest{' '}
          {ticketPage.items.length} tickets, not the full history. The backend
          does not provide an analytics endpoint.
        </p>
      ) : null}

      <TicketDistributionCharts metrics={metrics} />

      {approvalScan &&
      (approvalScan.failedRequests > 0 ||
        approvalScan.incompleteDraftHistory > 0 ||
        approvalScan.totalTickets > approvalScan.ticketsScanned) ? (
        <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
          Pending draft count covers a partial scan of the latest{' '}
          {approvalScan.ticketsScanned} of {approvalScan.totalTickets} tickets.
          Open Response approvals for scan details.
        </p>
      ) : null}

      <Card className="mt-5">
        <CardHeader className="flex flex-row items-center justify-between gap-3 border-b pb-4">
          <div>
            <CardTitle>Recent tickets</CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">
              Newest records returned by the support API
            </p>
          </div>
          <Button asChild size="sm" variant="outline">
            <Link to="/tickets">
              View tickets
              <ArrowUpRight className="size-3.5" />
            </Link>
          </Button>
        </CardHeader>
        <CardContent className="divide-y p-0">
          {ticketPage.items.slice(0, 6).map((ticket) => (
            <Link
              className="flex items-center gap-3 px-5 py-3.5 transition-colors hover:bg-muted/40"
              key={ticket.id}
              to={`/tickets/${ticket.id}`}
            >
              <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-blue-50 text-primary">
                <Ticket aria-hidden="true" className="size-4" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-semibold text-primary">
                  {ticket.ticket_number}
                </span>
                <span className="mt-1 block truncate text-sm font-medium">
                  {ticket.subject}
                </span>
              </span>
              <span className="hidden items-center gap-2 sm:flex">
                <StatusBadge value={ticket.priority} />
                <StatusBadge value={ticket.status} />
              </span>
              <span className="hidden text-xs text-muted-foreground md:block">
                {formatDateOnly(ticket.created_at)}
              </span>
            </Link>
          ))}
          {ticketPage.items.length === 0 ? (
            <div className="px-5 py-10 text-center text-sm text-muted-foreground">
              No tickets have been created yet.
            </div>
          ) : null}
        </CardContent>
      </Card>
    </section>
  );
}

function MetricCard({
  icon,
  label,
  value,
  detail,
  tone,
  link,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  detail: string;
  tone: 'blue' | 'amber' | 'violet' | 'green';
  link?: string;
}) {
  const toneClass = {
    blue: 'bg-blue-50 text-blue-700',
    amber: 'bg-amber-50 text-amber-700',
    violet: 'bg-violet-50 text-violet-700',
    green: 'bg-emerald-50 text-emerald-700',
  }[tone];
  const content = (
    <Card
      className={`h-full transition-shadow ${link ? 'hover:shadow-md' : ''}`}
    >
      <CardContent className="p-4">
        <div className="flex items-center justify-between gap-3">
          <span className="text-xs font-medium text-muted-foreground">{label}</span>
          <span className={`grid size-8 place-items-center rounded-lg ${toneClass}`}>
            {icon}
          </span>
        </div>
        <p className="mt-4 text-2xl font-semibold tracking-tight">{value}</p>
        <p className="mt-1 text-[11px] text-muted-foreground">{detail}</p>
      </CardContent>
    </Card>
  );
  return link ? <Link to={link}>{content}</Link> : content;
}
