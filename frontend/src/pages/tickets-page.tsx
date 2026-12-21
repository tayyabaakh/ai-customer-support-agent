import { useCallback, useEffect, useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight, RefreshCw, Search } from 'lucide-react';

import { getApiErrorMessage } from '@/api/client';
import { classificationApi } from '@/api/classification.api';
import { ticketsApi } from '@/api/tickets.api';
import {
  type TicketClassificationSummary,
  TicketTable,
} from '@/components/tickets/ticket-table';
import { TicketCreateDialog } from '@/components/tickets/ticket-create-dialog';
import {
  ErrorState,
  LoadingState,
} from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { mapWithConcurrency } from '@/lib/async';
import type {
  TicketCategory,
  TicketPage,
  TicketPriority,
} from '@/types/api';

const PAGE_SIZE = 20;
const CATEGORIES: TicketCategory[] = [
  'billing',
  'shipping',
  'product',
  'technical',
  'account',
  'returns',
  'general',
];

type SortMode = 'newest' | 'oldest' | 'priority';

function FilterSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: string[];
}) {
  return (
    <label className="flex min-w-32 flex-col gap-1.5 text-[11px] font-medium text-muted-foreground">
      {label}
      <select
        className="h-9 rounded-md border border-input bg-background px-2.5 text-xs font-medium text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/40"
        onChange={(event) => onChange(event.target.value)}
        value={value}
      >
        <option value="all">All {label.toLowerCase()}</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {option.replaceAll('_', ' ')}
          </option>
        ))}
      </select>
    </label>
  );
}

export function TicketsPage() {
  const [page, setPage] = useState<TicketPage | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [priority, setPriority] = useState('all');
  const [source, setSource] = useState('all');
  const [category, setCategory] = useState('all');
  const [sort, setSort] = useState<SortMode>('newest');
  const [categories, setCategories] = useState<
    Record<number, TicketClassificationSummary>
  >({});
  const [categoryErrors, setCategoryErrors] = useState(0);

  const loadPage = useCallback(async () => {
    try {
      const { data } = await ticketsApi.list({
        limit: PAGE_SIZE,
        offset: pageIndex * PAGE_SIZE,
      });
      setPage(data);
      setError(null);
    } catch (requestError) {
      setError(getApiErrorMessage(requestError, 'Could not load tickets.'));
    } finally {
      setLoading(false);
    }
  }, [pageIndex]);

  useEffect(() => {
    // The loader updates state only after the asynchronous API request settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadPage();
  }, [loadPage, refreshKey]);

  useEffect(() => {
    if (!page?.items.length) {
      return;
    }
    let active = true;
    void mapWithConcurrency(page.items, 4, async (ticket) => {
      const { data } = await classificationApi.list(ticket.id, 1, 0);
      return { ticketId: ticket.id, category: data.items[0]?.category ?? null };
    }).then((results) => {
      if (!active) return;
      const next: Record<number, TicketClassificationSummary> = {};
      let failed = 0;
      for (let index = 0; index < results.length; index += 1) {
        const result = results[index];
        const ticket = page.items[index];
        if (result?.status === 'fulfilled') {
          next[result.value.ticketId] = {
            category: result.value.category,
            failed: false,
          };
        } else {
          failed += 1;
          if (ticket) {
            next[ticket.id] = { category: null, failed: true };
          }
        }
      }
      setCategories(next);
      setCategoryErrors(failed);
    });
    return () => {
      active = false;
    };
  }, [page]);

  function refreshPage() {
    setLoading(true);
    setError(null);
    setRefreshKey((value) => value + 1);
  }

  const filteredTickets = useMemo(() => {
    if (!page) return [];
    const query = search.trim().toLowerCase();
    const filtered = page.items.filter((ticket) => {
      const matchesSearch =
        !query ||
        ticket.ticket_number.toLowerCase().includes(query) ||
        ticket.subject.toLowerCase().includes(query) ||
        ticket.description.toLowerCase().includes(query);
      const matchesStatus = status === 'all' || ticket.status === status;
      const matchesPriority = priority === 'all' || ticket.priority === priority;
      const matchesSource = source === 'all' || ticket.source === source;
      const matchesCategory =
        category === 'all' ||
        categories[ticket.id]?.category === category;
      return (
        matchesSearch &&
        matchesStatus &&
        matchesPriority &&
        matchesSource &&
        matchesCategory
      );
    });
    const priorityRank: Record<TicketPriority, number> = {
      urgent: 0,
      high: 1,
      medium: 2,
      low: 3,
    };
    if (sort === 'oldest') {
      filtered.sort(
        (left, right) =>
          new Date(left.created_at).getTime() -
          new Date(right.created_at).getTime(),
      );
    } else if (sort === 'priority') {
      filtered.sort(
        (left, right) =>
          priorityRank[left.priority] - priorityRank[right.priority],
      );
    }
    return filtered;
  }, [categories, category, page, priority, search, sort, source, status]);

  function onCreated() {
    setPageIndex(0);
    refreshPage();
  }

  function changePage(nextPage: number) {
    setLoading(true);
    setError(null);
    setPageIndex(nextPage);
  }

  const pageCount = page ? Math.max(1, Math.ceil(page.total / PAGE_SIZE)) : 1;
  const start = page && page.total > 0 ? page.offset + 1 : 0;
  const end = page ? Math.min(page.offset + page.items.length, page.total) : 0;

  return (
    <section>
      <PageHeader
        description="Track customer issues, manage ticket status, and open the full support record."
        eyebrow="Support operations"
        title="Tickets"
        actions={<TicketCreateDialog onCreated={onCreated} />}
      />

      <Card className="mb-4">
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[minmax(220px,1.3fr)_repeat(4,minmax(125px,0.7fr))_minmax(135px,0.7fr)]">
            <label className="relative flex flex-col gap-1.5 text-[11px] font-medium text-muted-foreground">
              Search this page
              <Search
                aria-hidden="true"
                className="absolute top-[29px] left-3 size-3.5 text-muted-foreground"
              />
              <Input
                className="h-9 pl-9 text-xs"
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Ticket number, subject…"
                value={search}
              />
            </label>
            <FilterSelect
              label="Status"
              onChange={setStatus}
              options={['open', 'in_progress', 'waiting', 'resolved', 'closed']}
              value={status}
            />
            <FilterSelect
              label="Priority"
              onChange={setPriority}
              options={['low', 'medium', 'high', 'urgent']}
              value={priority}
            />
            <FilterSelect
              label="Source"
              onChange={setSource}
              options={['website', 'email', 'telegram', 'manual']}
              value={source}
            />
            <FilterSelect
              label="Category"
              onChange={setCategory}
              options={CATEGORIES}
              value={category}
            />
            <label className="flex flex-col gap-1.5 text-[11px] font-medium text-muted-foreground">
              Sort this page
              <select
                className="h-9 rounded-md border border-input bg-background px-2.5 text-xs font-medium text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/40"
                onChange={(event) => setSort(event.target.value as SortMode)}
                value={sort}
              >
                <option value="newest">Newest first</option>
                <option value="oldest">Oldest first</option>
                <option value="priority">Highest priority</option>
              </select>
            </label>
          </div>
          <p className="text-xs leading-5 text-muted-foreground">
            Search, filters, and sorting apply to the current {PAGE_SIZE}-ticket
            API page. The backend does not provide server-side search or filters.
          </p>
        </CardContent>
      </Card>

      {categoryErrors > 0 && !loading ? (
        <p className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Category data could not be loaded for {categoryErrors} ticket
          {categoryErrors === 1 ? '' : 's'} on this page. Category filtering may
          be incomplete.
        </p>
      ) : null}

      <div className="mb-3 flex items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          {loading
            ? 'Loading tickets…'
            : `${start}–${end} of ${page?.total ?? 0} tickets · ${filteredTickets.length} visible after filters`}
        </p>
        <Button
          aria-label="Refresh tickets"
          disabled={loading}
          onClick={refreshPage}
          size="sm"
          variant="ghost"
        >
          <RefreshCw className={`size-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
      </div>

      {loading ? (
        <LoadingState label="Loading tickets" />
      ) : error ? (
        <ErrorState message={error} onRetry={refreshPage} />
      ) : (
        <>
          <TicketTable categories={categories} tickets={filteredTickets} />
          <div className="mt-4 flex items-center justify-between">
            <span className="text-xs text-muted-foreground">
              Page {pageIndex + 1} of {pageCount}
            </span>
            <div className="flex gap-2">
              <Button
                disabled={pageIndex === 0 || loading}
                onClick={() => changePage(Math.max(0, pageIndex - 1))}
                size="sm"
                variant="outline"
              >
                <ChevronLeft className="size-4" />
                Previous
              </Button>
              <Button
                disabled={!page || pageIndex + 1 >= pageCount || loading}
                onClick={() => changePage(pageIndex + 1)}
                size="sm"
                variant="outline"
              >
                Next
                <ChevronRight className="size-4" />
              </Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
