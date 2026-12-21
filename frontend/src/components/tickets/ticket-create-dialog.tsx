import { useEffect, useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { Plus } from 'lucide-react';
import { useForm, type UseFormRegister } from 'react-hook-form';
import { useNavigate } from 'react-router-dom';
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
import type { Ticket, TicketCreateRequest } from '@/types/api';

const ticketFormSchema = z.object({
  customer_id: z.string().regex(/^[1-9]\d*$/, 'Enter an existing customer ID.'),
  assigned_user_id: z
    .union([z.literal(''), z.string().regex(/^[1-9]\d*$/)])
    .optional(),
  subject: z.string().trim().min(1).max(500),
  description: z.string().trim().min(1),
  status: z.enum(['open', 'in_progress', 'waiting', 'resolved', 'closed']),
  priority: z.enum(['low', 'medium', 'high', 'urgent']),
  source: z.enum(['website', 'email', 'telegram', 'manual']),
});

type TicketFormValues = z.infer<typeof ticketFormSchema>;

const initialValues: TicketFormValues = {
  customer_id: '',
  assigned_user_id: '',
  subject: '',
  description: '',
  status: 'open',
  priority: 'medium',
  source: 'manual',
};

function SelectField({
  id,
  label,
  options,
  register,
}: {
  id: 'status' | 'priority' | 'source';
  label: string;
  options: readonly string[];
  register: UseFormRegister<TicketFormValues>;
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

export function TicketCreateDialog({
  onCreated,
}: {
  onCreated: (ticket: Ticket) => void;
}) {
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<TicketFormValues>({
    resolver: zodResolver(ticketFormSchema),
    defaultValues: initialValues,
  });

  useEffect(() => {
    if (open) reset(initialValues);
  }, [open, reset]);

  async function submit(values: TicketFormValues) {
    if (submitting) return;
    setSubmitting(true);
    const payload: TicketCreateRequest = {
      customer_id: Number(values.customer_id),
      assigned_user_id: values.assigned_user_id?.trim()
        ? Number(values.assigned_user_id)
        : null,
      subject: values.subject.trim(),
      description: values.description.trim(),
      status: values.status,
      priority: values.priority,
      source: values.source,
    };
    try {
      const { data } = await ticketsApi.create(payload);
      onCreated(data);
      toast.success(`Ticket ${data.ticket_number} created.`);
      setOpen(false);
      navigate(`/tickets/${data.id}`);
    } catch (error) {
      toast.error(getApiErrorMessage(error, 'Could not create the ticket.'));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog
      onOpenChange={(nextOpen) => {
        if (!submitting) setOpen(nextOpen);
      }}
      open={open}
    >
      <DialogTrigger asChild>
        <Button>
          <Plus aria-hidden="true" className="size-4" />
          New ticket
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Create ticket</DialogTitle>
          <DialogDescription>
            Enter an existing customer ID. Customer records are not created here.
          </DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={handleSubmit(submit)} noValidate>
          <div className="space-y-2">
            <Label htmlFor="customer_id">Existing customer ID</Label>
            <Input
              id="customer_id"
              inputMode="numeric"
              {...register('customer_id')}
            />
            {errors.customer_id ? (
              <p className="text-xs text-destructive">
                {errors.customer_id.message}
              </p>
            ) : null}
          </div>
          <div className="space-y-2">
            <Label htmlFor="subject">Subject</Label>
            <Input id="subject" {...register('subject')} />
            {errors.subject ? (
              <p className="text-xs text-destructive">
                Subject is required and must be at most 500 characters.
              </p>
            ) : null}
          </div>
          <div className="space-y-2">
            <Label htmlFor="description">Description</Label>
            <Textarea
              className="min-h-28 resize-y"
              id="description"
              {...register('description')}
            />
            {errors.description ? (
              <p className="text-xs text-destructive">Description is required.</p>
            ) : null}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="assigned_user_id">Assigned staff ID (optional)</Label>
              <Input
                id="assigned_user_id"
                inputMode="numeric"
                {...register('assigned_user_id')}
              />
            </div>
            <SelectField
              id="source"
              label="Source"
              options={['website', 'email', 'telegram', 'manual']}
              register={register}
            />
            <SelectField
              id="status"
              label="Status"
              options={['open', 'in_progress', 'waiting', 'resolved', 'closed']}
              register={register}
            />
            <SelectField
              id="priority"
              label="Priority"
              options={['low', 'medium', 'high', 'urgent']}
              register={register}
            />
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
              {submitting ? 'Creating…' : 'Create ticket'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
