import { useCallback, useEffect, useMemo, useState } from 'react';
import { Check, RefreshCw } from 'lucide-react';

import {
  scanRecentDrafts,
  type ApprovalQueueScan,
  type ScannedDraft,
} from '@/api/approval-queue.api';
import { getApiErrorMessage } from '@/api/client';
import { DraftReviewDialog } from '@/components/approvals/draft-review-dialog';
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { StatusBadge } from '@/components/shared/status-badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { formatDate } from '@/lib/format';
import type { ResponseDraft } from '@/types/api';

const TICKET_SCAN_LIMIT = 20;

export function ApprovalsPage() {
  const [items, setItems] = useState<ScannedDraft[]>([]);
  const [scan, setScan] = useState<ApprovalQueueScan | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ScannedDraft | null>(null);

  const loadQueue = useCallback(async () => {
    try {
      const result = await scanRecentDrafts(TICKET_SCAN_LIMIT);
      setItems(result.items);
      setScan(result.scan);
      setError(null);
    } catch (requestError) {
      setError(
        getApiErrorMessage(requestError, 'Could not load response drafts.'),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // The loader updates state only after the asynchronous API request settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadQueue();
  }, [loadQueue]);

  function refreshQueue() {
    setLoading(true);
    setError(null);
    void loadQueue();
  }

  const pending = useMemo(
    () => items.filter((item) => item.draft.status === 'pending_approval'),
    [items],
  );

  function updateDraft(updatedDraft: ResponseDraft) {
    setItems((current) =>
      current.map((item) =>
        item.draft.id === updatedDraft.id
          ? { ...item, draft: updatedDraft }
          : item,
      ),
    );
    setSelected((current) =>
      current?.draft.id === updatedDraft.id
        ? { ...current, draft: updatedDraft }
        : current,
    );
  }

  return (
    <section>
      <PageHeader
        description="Review AI-generated drafts before any human approval. Approval does not send a response."
        eyebrow="Human review"
        title="Response approvals"
        actions={
          <Button
            disabled={loading}
            onClick={refreshQueue}
            variant="outline"
          >
            <RefreshCw className={`size-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh queue
          </Button>
        }
      />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-100 bg-blue-50/60 px-4 py-3 text-xs leading-5 text-blue-900">
        <p>
          This queue scans drafts for the {TICKET_SCAN_LIMIT} most recent
          tickets. The backend does not provide a global draft queue.
        </p>
        <span className="shrink-0 font-medium">
          {scan ? `${scan.ticketsScanned} tickets scanned` : 'Queue scope limited'}
        </span>
      </div>

      {scan &&
      (scan.failedRequests > 0 ||
        scan.incompleteDraftHistory > 0 ||
        scan.totalTickets > scan.ticketsScanned) ? (
        <div className="mb-5 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-5 text-amber-900" role="status">
          Results are partial
          {scan.totalTickets > scan.ticketsScanned
            ? `: showing drafts for ${scan.ticketsScanned} of ${scan.totalTickets} tickets`
            : ''}
          {scan.failedRequests > 0
            ? `; ${scan.failedRequests} ticket draft request(s) failed`
            : ''}
          {scan.incompleteDraftHistory > 0
            ? `; ${scan.incompleteDraftHistory} ticket(s) have more than 100 drafts`
            : ''}
          . Refresh after resolving errors or open older tickets individually.
        </div>
      ) : null}

      {loading ? (
        <LoadingState label="Scanning recent ticket drafts" />
      ) : error ? (
        <ErrorState message={error} onRetry={refreshQueue} />
      ) : pending.length === 0 ? (
        <EmptyState
          title="No pending drafts in this scan"
          description="There are no pending response drafts among the tickets currently scanned."
        />
      ) : (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-sm font-semibold">
              Pending review <span className="text-muted-foreground">({pending.length})</span>
            </p>
            <span className="text-xs text-muted-foreground">
              Most recently generated first
            </span>
          </div>
          {pending.map(({ ticket, draft }) => (
            <Card
              className="grid gap-4 p-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:p-5"
              key={draft.id}
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold text-primary">
                    {ticket.ticket_number}
                  </span>
                  <StatusBadge value={draft.status} />
                  <StatusBadge
                    value={draft.answerable ? 'answerable' : 'insufficient_information'}
                  />
                </div>
                <p className="mt-2 truncate text-sm font-semibold">{ticket.subject}</p>
                <p className="mt-1 line-clamp-2 text-sm leading-5 text-muted-foreground">
                  {draft.response_text}
                </p>
                <p className="mt-2 text-xs text-muted-foreground">
                  Draft #{draft.id} · Generated {formatDate(draft.generated_at)} ·{' '}
                  {draft.sources.length} source{draft.sources.length === 1 ? '' : 's'}
                </p>
              </div>
              <Button
                onClick={() => setSelected({ ticket, draft })}
                variant="outline"
              >
                <Check aria-hidden="true" className="size-4" />
                Review
              </Button>
            </Card>
          ))}
        </div>
      )}

      {selected ? (
        <DraftReviewDialog
          draft={selected.draft}
          onOpenChange={(open) => {
            if (!open) setSelected(null);
          }}
          onUpdated={updateDraft}
          open={Boolean(selected)}
          ticket={selected.ticket}
        />
      ) : null}
    </section>
  );
}
