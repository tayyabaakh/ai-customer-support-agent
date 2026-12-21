import { useCallback, useEffect, useMemo, useState } from 'react';
import { Info, RefreshCw } from 'lucide-react';

import { getApiErrorMessage } from '@/api/client';
import { ticketsApi } from '@/api/tickets.api';
import { TicketDistributionCharts } from '@/components/dashboard/ticket-distribution-charts';
import { ErrorState, LoadingState } from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { summarizeTickets } from '@/lib/ticket-metrics';
import type { TicketPage } from '@/types/api';

const ANALYTICS_LIMIT = 100;

export function AnalyticsPage() {
  const [page, setPage] = useState<TicketPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const load = useCallback(async () => {
    try {
      const { data } = await ticketsApi.list({
        limit: ANALYTICS_LIMIT,
        offset: 0,
      });
      setPage(data);
      setError(null);
    } catch (requestError) {
      setError(
        getApiErrorMessage(requestError, 'Could not load ticket analytics.'),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  function refresh() {
    setLoading(true);
    setError(null);
    setRefreshKey((value) => value + 1);
  }

  useEffect(() => {
    // The loader updates state only after the asynchronous API request settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load, refreshKey]);

  const metrics = useMemo(
    () => (page ? summarizeTickets(page.items, page.total) : null),
    [page],
  );

  return (
    <section>
      <PageHeader
        description="Ticket distributions computed from records returned by the existing ticket API."
        eyebrow="Operational insights"
        title="Analytics"
        actions={
          <Button
            disabled={loading}
            onClick={refresh}
            variant="outline"
          >
            <RefreshCw className={`size-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        }
      />

      {loading && !page ? (
        <LoadingState label="Loading ticket analytics" />
      ) : error && !page ? (
        <ErrorState
          message={error}
          onRetry={refresh}
        />
      ) : page && metrics ? (
        <>
          <div className="mb-5 grid gap-3 sm:grid-cols-3">
            <SummaryCard label="Total tickets" value={page.total.toLocaleString()} />
            <SummaryCard
              label="Records in charts"
              value={metrics.loaded.toLocaleString()}
            />
            <SummaryCard
              label="Coverage"
              value={metrics.isComplete ? 'Complete' : 'Latest 100'}
            />
          </div>
          {page.total > page.items.length ? (
            <div className="mb-5 flex gap-2 rounded-lg border border-blue-100 bg-blue-50/60 px-4 py-3 text-xs leading-5 text-blue-900">
              <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <p>
                Charts reflect the latest {page.items.length} tickets out of{' '}
                {page.total}. The API does not expose a snapshot or analytics
                endpoint, so these distributions are not full-history totals.
              </p>
            </div>
          ) : null}
          {error ? (
            <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              Refresh failed; showing the last successful ticket snapshot.
              {` ${error}`}
            </p>
          ) : null}
          <TicketDistributionCharts metrics={metrics} />

          <Card className="mt-5">
            <CardHeader>
              <CardTitle className="text-sm">Unavailable aggregates</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3 text-xs text-muted-foreground sm:grid-cols-3">
              <p className="rounded-lg bg-muted/40 p-3">
                Category and classification distributions require per-ticket
                history calls; no global classification report is available.
              </p>
              <p className="rounded-lg bg-muted/40 p-3">
                Draft approval totals are not available because there is no
                global draft queue endpoint.
              </p>
              <p className="rounded-lg bg-muted/40 p-3">
                Customer totals and customer breakdowns are unavailable; staff
                have no customer listing endpoint.
              </p>
            </CardContent>
          </Card>
        </>
      ) : null}
    </section>
  );
}

function SummaryCard({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
        <p className="mt-2 text-xl font-semibold">{value}</p>
      </CardContent>
    </Card>
  );
}
