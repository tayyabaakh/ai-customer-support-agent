import { useCallback, useEffect, useState } from 'react';
import { LoaderCircle, Sparkles } from 'lucide-react';
import { toast } from 'sonner';

import { getApiErrorMessage } from '@/api/client';
import { classificationApi } from '@/api/classification.api';
import { ErrorState, EmptyState, LoadingState } from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { ClassificationSummary } from '@/components/classification/classification-summary';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { formatDate } from '@/lib/format';
import type { Classification } from '@/types/api';

export function ClassificationPanel({
  ticketId,
  onClassified,
  showHeader = true,
}: {
  ticketId: number;
  onClassified?: (classification: Classification) => void;
  showHeader?: boolean;
}) {
  const [history, setHistory] = useState<Classification[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    try {
      const { data } = await classificationApi.list(ticketId, 20, 0);
      setHistory(data.items);
      setSelectedId(data.items[0]?.id ?? null);
      setError(null);
    } catch (requestError) {
      setError(
        getApiErrorMessage(requestError, 'Could not load classification history.'),
      );
    } finally {
      setLoading(false);
    }
  }, [ticketId]);

  useEffect(() => {
    // The loader updates state only after the asynchronous API request settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadHistory();
  }, [loadHistory]);

  function refreshHistory() {
    setLoading(true);
    setError(null);
    void loadHistory();
  }

  async function runClassification() {
    setRunning(true);
    try {
      const { data } = await classificationApi.run(ticketId);
      setHistory((items) => [data, ...items].slice(0, 20));
      setSelectedId(data.id);
      onClassified?.(data);
      toast.success('Classification completed.');
    } catch (requestError) {
      toast.error(
        getApiErrorMessage(
          requestError,
          'Classification could not be completed. You can retry.',
        ),
      );
    } finally {
      setRunning(false);
    }
  }

  const selected = history.find((item) => item.id === selectedId) ?? history[0];

  return (
    <section className="space-y-5">
      {showHeader ? (
        <PageHeader
          description="Review past AI-assisted classifications or run a new analysis. Results are advisory."
          eyebrow="AI assistance"
          title="Classification"
          actions={
            <Button disabled={running} onClick={runClassification}>
              {running ? (
                <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
              ) : (
                <Sparkles aria-hidden="true" className="size-4" />
              )}
              {running ? 'Classifying…' : 'Run classification'}
            </Button>
          }
        />
      ) : (
        <div className="flex justify-end">
          <Button disabled={running} onClick={runClassification}>
            {running ? (
              <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
            ) : (
              <Sparkles aria-hidden="true" className="size-4" />
            )}
            {running ? 'Classifying…' : 'Run classification'}
          </Button>
        </div>
      )}

      {loading ? (
        <LoadingState label="Loading classification history" />
      ) : error ? (
        <ErrorState message={error} onRetry={refreshHistory} />
      ) : history.length === 0 ? (
        <EmptyState
          title="No classification history"
          description="Run an analysis to create the first saved classification for this ticket."
          action={
            <Button disabled={running} onClick={runClassification}>
              <Sparkles className="size-4" />
              Run classification
            </Button>
          }
        />
      ) : (
        <>
          <Card>
            <CardHeader className="border-b pb-4">
              <CardTitle>History</CardTitle>
              <p className="text-xs text-muted-foreground">
                Latest 20 saved classifications for ticket #{ticketId}
              </p>
            </CardHeader>
            <CardContent className="divide-y p-0">
              {history.map((item) => (
                <button
                  className="flex w-full items-center justify-between gap-4 px-5 py-3.5 text-left transition-colors hover:bg-muted/50"
                  key={item.id}
                  onClick={() => setSelectedId(item.id)}
                  type="button"
                  aria-pressed={selectedId === item.id}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium">
                      {item.intent.replaceAll('_', ' ')} · {item.category}
                    </span>
                    <span className="mt-1 block text-xs text-muted-foreground">
                      {formatDate(item.created_at)} · {item.model_name}
                    </span>
                  </span>
                  <span className="text-xs font-medium text-primary">
                    {selectedId === item.id
                      ? 'Selected'
                      : `${Math.round(item.confidence * 100)}%`}
                  </span>
                </button>
              ))}
            </CardContent>
          </Card>
          {selected ? <ClassificationSummary classification={selected} /> : null}
        </>
      )}
    </section>
  );
}
