import { useCallback, useEffect, useState } from 'react';
import { FileText, LoaderCircle, RefreshCw, Sparkles } from 'lucide-react';
import { toast } from 'sonner';

import { getApiErrorMessage } from '@/api/client';
import { draftsApi } from '@/api/drafts.api';
import { DraftReviewDialog } from '@/components/approvals/draft-review-dialog';
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '@/components/shared/feedback';
import { StatusBadge } from '@/components/shared/status-badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { formatDate } from '@/lib/format';
import type { ResponseDraft, Ticket } from '@/types/api';

export function TicketDraftsPanel({ ticket }: { ticket: Ticket }) {
  const [drafts, setDrafts] = useState<ResponseDraft[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ResponseDraft | null>(null);

  const loadDrafts = useCallback(async () => {
    try {
      const { data } = await draftsApi.list(ticket.id, 20, 0);
      setDrafts(data.items);
      setTotal(data.total);
      setError(null);
    } catch (requestError) {
      setError(
        getApiErrorMessage(requestError, 'Could not load response drafts.'),
      );
    } finally {
      setLoading(false);
    }
  }, [ticket.id]);

  useEffect(() => {
    // The loader updates state only after the asynchronous API request settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadDrafts();
  }, [loadDrafts]);

  function refreshDrafts() {
    setLoading(true);
    setError(null);
    void loadDrafts();
  }

  async function generateDraft() {
    setGenerating(true);
    try {
      const { data } = await draftsApi.generate(ticket.id);
      setDrafts((current) => [data, ...current].slice(0, 20));
      setTotal((current) => current + 1);
      setSelected(data);
      toast.success('Draft generated and saved for human review.');
    } catch (requestError) {
      toast.error(
        getApiErrorMessage(
          requestError,
          'The response draft could not be generated.',
        ),
      );
    } finally {
      setGenerating(false);
    }
  }

  function updateDraft(updatedDraft: ResponseDraft) {
    setDrafts((current) =>
      current.map((draft) =>
        draft.id === updatedDraft.id ? updatedDraft : draft,
      ),
    );
    setSelected((current) =>
      current?.id === updatedDraft.id ? updatedDraft : current,
    );
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-3 border-b pb-4">
        <div>
          <CardTitle>Response drafts</CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            {total} saved draft{total === 1 ? '' : 's'} · approval never sends a message
          </p>
        </div>
        <div className="flex gap-2">
          <Button
            aria-label="Refresh drafts"
            disabled={loading}
            onClick={refreshDrafts}
            size="icon"
            variant="outline"
          >
            <RefreshCw className={`size-4 ${loading ? 'animate-spin' : ''}`} />
          </Button>
          <Button disabled={generating} onClick={generateDraft}>
            {generating ? (
              <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
            ) : (
              <Sparkles aria-hidden="true" className="size-4" />
            )}
            {generating ? 'Generating…' : 'Generate draft'}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="pt-4">
        {loading ? (
          <LoadingState label="Loading draft history" />
        ) : error ? (
          <ErrorState message={error} onRetry={refreshDrafts} />
        ) : drafts.length === 0 ? (
          <EmptyState
            title="No response drafts yet"
            description="Generate a grounded draft to start a human review. Nothing is sent to the customer."
            action={
              <Button disabled={generating} onClick={generateDraft}>
                <Sparkles className="size-4" />
                Generate draft
              </Button>
            }
          />
        ) : (
          <div className="space-y-3">
            {total > drafts.length ? (
              <p className="text-xs text-muted-foreground">
                Showing the latest {drafts.length} of {total} drafts.
              </p>
            ) : null}
            {drafts.map((draft) => (
              <button
                className="flex w-full items-center gap-3 rounded-lg border p-3 text-left transition-colors hover:bg-muted/40 sm:p-4"
                key={draft.id}
                onClick={() => setSelected(draft)}
                type="button"
              >
                <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground">
                  <FileText aria-hidden="true" className="size-4" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium">Draft #{draft.id}</span>
                    <StatusBadge value={draft.status} />
                    <StatusBadge
                      value={draft.answerable ? 'answerable' : 'insufficient_information'}
                    />
                  </span>
                  <span className="mt-1 block truncate text-xs text-muted-foreground">
                    {draft.response_text}
                  </span>
                </span>
                <span className="hidden shrink-0 text-xs text-muted-foreground sm:block">
                  {formatDate(draft.generated_at)}
                </span>
              </button>
            ))}
          </div>
        )}
      </CardContent>
      {selected ? (
        <DraftReviewDialog
          draft={selected}
          onOpenChange={(open) => {
            if (!open) setSelected(null);
          }}
          onUpdated={updateDraft}
          open={Boolean(selected)}
          ticket={ticket}
        />
      ) : null}
    </Card>
  );
}
