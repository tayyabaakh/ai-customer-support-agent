import { useEffect, useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { Pencil } from 'lucide-react';
import { useForm, type UseFormRegister } from 'react-hook-form';
import { toast } from 'sonner';
import { z } from 'zod';

import { getApiErrorMessage } from '@/api/client';
import { ticketsApi } from '@/api/tickets.api';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import type { Ticket, TicketUpdateRequest } from '@/types/api';

const editSchema = z.object({
  subject: z.string().trim().min(1).max(500),
  description: z.string().trim().min(1),
  assigned_user_id: z
    .union([z.literal(''), z.string().regex(/^[1-9]\d*$/)])
    .optional(),
  status: z.enum(['open', 'in_progress', 'waiting', 'resolved', 'closed']),
  priority: z.enum(['low', 'medium', 'high', 'urgent']),
  source: z.enum(['website', 'email', 'telegram', 'manual']),
});

type EditValues = z.infer<typeof editSchema>;

function NativeSelect({
  id,
  label,
  options,
  register,
}: {
  id: 'status' | 'priority' | 'source';
  label: string;
  options: readonly string[];
  register: UseFormRegister<EditValues>;
}) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <select
        className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/40"
        id={id}
        {...register(id)}
      >
        {options.map((option) => (
          <option key={option} value={option}>
            {option.replaceAll('_', ' ')}
          </option>
        ))}
      </select>
    </div>
  );
}

export function TicketEditDialog({
  ticket,
  onUpdated,
}: {
  ticket: Ticket;
  onUpdated: (ticket: Ticket) => void;
}) {
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<EditValues>({
    resolver: zodResolver(editSchema),
    defaultValues: {
      subject: ticket.subject,
      description: ticket.description,
      assigned_user_id: ticket.assigned_user_id?.toString() ?? '',
      status: ticket.status,
      priority: ticket.priority,
      source: ticket.source,
    },
  });

  useEffect(() => {
    if (open) {
      reset({
        subject: ticket.subject,
        description: ticket.description,
        assigned_user_id: ticket.assigned_user_id?.toString() ?? '',
        status: ticket.status,
        priority: ticket.priority,
        source: ticket.source,
      });
    }
  }, [open, reset, ticket]);

  async function submit(values: EditValues) {
    const payload: TicketUpdateRequest = {
      subject: values.subject.trim(),
      description: values.description.trim(),
      assigned_user_id: values.assigned_user_id?.trim()
        ? Number(values.assigned_user_id)
        : null,
      status: values.status,
      priority: values.priority,
      source: values.source,
    };
    setSubmitting(true);
    try {
      const { data } = await ticketsApi.update(ticket.id, payload);
      onUpdated(data);
      toast.success('Ticket updated.');
      setOpen(false);
    } catch (error) {
      toast.error(getApiErrorMessage(error, 'Could not update the ticket.'));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog onOpenChange={setOpen} open={open}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline">
          <Pencil aria-hidden="true" className="size-3.5" />
          Edit ticket
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Update {ticket.ticket_number}</DialogTitle>
          <DialogDescription>
            Changes are saved to the ticket record. Status transitions are
            validated by the backend.
          </DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={handleSubmit(submit)} noValidate>
          <div className="space-y-2">
            <Label htmlFor="edit-subject">Subject</Label>
            <Input id="edit-subject" {...register('subject')} />
            {errors.subject ? (
              <p className="text-xs text-destructive">Subject is required.</p>
            ) : null}
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-description">Description</Label>
            <Textarea
              className="min-h-28 resize-y"
              id="edit-description"
              {...register('description')}
            />
            {errors.description ? (
              <p className="text-xs text-destructive">Description is required.</p>
            ) : null}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <NativeSelect
              id="status"
              label="Status"
              options={['open', 'in_progress', 'waiting', 'resolved', 'closed']}
              register={register}
            />
            <NativeSelect
              id="priority"
              label="Priority"
              options={['low', 'medium', 'high', 'urgent']}
              register={register}
            />
            <NativeSelect
              id="source"
              label="Source"
              options={['website', 'email', 'telegram', 'manual']}
              register={register}
            />
            <div className="space-y-2">
              <Label htmlFor="edit-assigned_user_id">Assigned staff ID</Label>
              <Input
                id="edit-assigned_user_id"
                inputMode="numeric"
                {...register('assigned_user_id')}
              />
              <p className="text-xs text-muted-foreground">
                Leave blank to clear the assignment.
              </p>
            </div>
          </div>
          <DialogFooter>
            <Button
              disabled={submitting}
              onClick={() => setOpen(false)}
              type="button"
              variant="outline"
            >
              Cancel
            </Button>
            <Button disabled={submitting} type="submit">
              {submitting ? 'Saving…' : 'Save changes'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
