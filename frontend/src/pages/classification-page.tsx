import { useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { ArrowUpRight, Search } from 'lucide-react';
import { useForm } from 'react-hook-form';
import { Link } from 'react-router-dom';
import { z } from 'zod';

import { getApiErrorMessage } from '@/api/client';
import { ticketsApi } from '@/api/tickets.api';
import { ClassificationPanel } from '@/components/classification/classification-panel';
import {
  ErrorState,
  LoadingState,
} from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { StatusBadge } from '@/components/shared/status-badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import type { Ticket } from '@/types/api';

const ticketLookupSchema = z.object({
  ticketId: z.string().regex(/^[1-9]\d*$/, 'Enter a positive ticket ID.'),
});

type LookupValues = z.infer<typeof ticketLookupSchema>;

export function ClassificationPage() {
  const [ticket, setTicket] = useState<Ticket | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LookupValues>({
    resolver: zodResolver(ticketLookupSchema),
    defaultValues: { ticketId: '' },
  });

  async function lookup(values: LookupValues) {
    setLoading(true);
    setError(null);
    setTicket(null);
    try {
      const { data } = await ticketsApi.get(Number(values.ticketId));
      setTicket(data);
    } catch (requestError) {
      setError(getApiErrorMessage(requestError, 'Could not load this ticket.'));
    } finally {
      setLoading(false);
    }
  }

  return (
    <section>
      <PageHeader
        description="Review saved AI classifications or run a new advisory analysis for a ticket."
        eyebrow="AI assistance"
        title="AI classification"
      />
      <Card className="mb-6">
        <CardContent className="p-5">
          <form
            className="flex flex-col gap-3 sm:flex-row sm:items-end"
            onSubmit={handleSubmit(lookup)}
            noValidate
          >
            <div className="w-full max-w-sm space-y-2">
              <Label htmlFor="ticketId">Ticket ID</Label>
              <Input
                id="ticketId"
                inputMode="numeric"
                placeholder="For example, 42"
                {...register('ticketId')}
              />
              {errors.ticketId ? (
                <p className="text-xs text-destructive">
                  {errors.ticketId.message}
                </p>
              ) : null}
            </div>
            <Button disabled={loading} type="submit">
              <Search aria-hidden="true" className="size-4" />
              Find ticket
            </Button>
            <Button asChild className="sm:ml-auto" variant="outline">
              <Link to="/tickets">
                Browse tickets
                <ArrowUpRight aria-hidden="true" className="size-4" />
              </Link>
            </Button>
          </form>
        </CardContent>
      </Card>

      {loading ? (
        <LoadingState label="Loading ticket" />
      ) : error ? (
        <ErrorState message={error} />
      ) : ticket ? (
        <div className="space-y-5">
          <Card>
            <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-xs font-semibold text-primary">
                  {ticket.ticket_number}
                </p>
                <p className="mt-1 text-sm font-semibold">{ticket.subject}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Ticket #{ticket.id}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <StatusBadge value={ticket.status} />
                <StatusBadge value={ticket.priority} />
              </div>
            </CardContent>
          </Card>
          <ClassificationPanel
            onClassified={(classification) =>
              setTicket((current) =>
                current
                  ? { ...current, priority: classification.priority }
                  : current,
              )
            }
            showHeader={false}
            ticketId={ticket.id}
          />
        </div>
      ) : (
        <div className="rounded-xl border border-dashed bg-card px-6 py-10 text-center">
          <p className="text-sm font-medium">Choose a ticket to review</p>
          <p className="mt-1 text-xs text-muted-foreground">
            Classification history is retrieved per ticket; there is no global
            classification endpoint.
          </p>
        </div>
      )}
    </section>
  );
}
