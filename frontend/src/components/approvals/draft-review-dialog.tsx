import { useState } from 'react';
import { CheckCircle2, Clipboard, XCircle } from 'lucide-react';
import { toast } from 'sonner';

import { getApiErrorMessage } from '@/api/client';
import { draftsApi } from '@/api/drafts.api';
import { StatusBadge } from '@/components/shared/status-badge';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { formatDate } from '@/lib/format';
import type { ResponseDraft, Ticket } from '@/types/api';

type ReviewAction = 'review' | 'approve' | 'reject';

export function DraftReviewDialog({
  ticket,
  draft,
  open,
  onOpenChange,
  onUpdated,
}: {
  ticket: Ticket;
  draft: ResponseDraft;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUpdated: (draft: ResponseDraft) => void;
}) {
  const [action, setAction] = useState<ReviewAction>('review');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);

  async function confirmAction() {
    if (action === 'review') return;
    if (action === 'reject' && reason.trim().length > 1000) {
      toast.error('The rejection reason must be 1,000 characters or fewer.');
      return;
    }
    setSaving(true);
    try {
      const { data } =
        action === 'approve'
          ? await draftsApi.approve(ticket.id, draft.id)
          : await draftsApi.reject(
              ticket.id,
              draft.id,
              reason.trim() || undefined,
            );
      onUpdated(data);
      toast.success(
        action === 'approve' ? 'Draft marked approved.' : 'Draft rejected.',
      );
      onOpenChange(false);
    } catch (error) {
      toast.error(
        getApiErrorMessage(error, 'The draft could not be updated.'),
      );
    } finally {
      setSaving(false);
    }
  }

  async function copyDraft() {
    try {
      await navigator.clipboard.writeText(draft.response_text);
      toast.success('Draft copied to clipboard.');
    } catch {
      toast.error('Clipboard access is unavailable in this browser.');
    }
  }

  return (
    <Dialog onOpenChange={onOpenChange} open={open}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>
            {action === 'approve'
              ? 'Confirm approval'
              : action === 'reject'
                ? 'Reject draft'
                : `Review draft · ${ticket.ticket_number}`}
          </DialogTitle>
          <DialogDescription>
            {action === 'approve'
              ? 'Approval records your decision only. It does not send a customer message or change the ticket status.'
              : action === 'reject'
                ? 'Rejection records your decision only. No customer message is sent.'
                : `${ticket.subject} · Draft #${draft.id} · ${formatDate(draft.generated_at)}`}
          </DialogDescription>
        </DialogHeader>

        {action === 'review' ? (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge value={draft.status} />
              <StatusBadge value={draft.answerable ? 'answerable' : 'insufficient_information'} />
              {!draft.answerable ? (
                <span className="text-xs text-muted-foreground">
                  The AI could not find sufficient evidence for a complete answer.
                </span>
              ) : null}
            </div>
            <section aria-labelledby="draft-copy-heading">
              <div className="mb-2 flex items-center justify-between gap-3">
                <h3 className="text-sm font-semibold" id="draft-copy-heading">
                  Generated response
                </h3>
                <Button onClick={copyDraft} size="sm" variant="outline">
                  <Clipboard aria-hidden="true" className="size-3.5" />
                  Copy
                </Button>
              </div>
              <div className="max-h-72 overflow-y-auto rounded-lg border bg-muted/30 p-4 text-sm leading-6 whitespace-pre-wrap">
                {draft.response_text}
              </div>
              <p className="mt-2 text-xs text-muted-foreground">
                Draft editing is not supported by the backend. This text is
                read-only and approval does not send it.
              </p>
            </section>
            <section>
              <h3 className="mb-2 text-sm font-semibold">Knowledge sources</h3>
              {draft.sources.length ? (
                <ul className="space-y-2">
                  {draft.sources.map((source, index) => (
                    <li
                      className="rounded-lg border px-3 py-2.5 text-xs"
                      key={`${source.document_id}-${source.chunk_index}-${index}`}
                    >
                      <p className="font-medium">{source.document_name}</p>
                      <p className="mt-1 text-muted-foreground">
                        {source.original_filename ?? 'Source file unavailable'}
                        {source.page_numbers.length
                          ? ` · Pages ${source.page_numbers.join(', ')}`
                          : source.page_number
                            ? ` · Page ${source.page_number}`
                            : ''}
                        {' · '}
                        Match {Math.round(source.score * 100)}%
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="rounded-lg border border-dashed px-3 py-4 text-xs text-muted-foreground">
                  No knowledge sources were returned for this draft.
                </p>
              )}
            </section>
            {draft.rejection_reason ? (
              <div className="rounded-lg bg-rose-50 p-3 text-sm text-rose-800">
                <span className="font-medium">Rejection note: </span>
                {draft.rejection_reason}
              </div>
            ) : null}
          </div>
        ) : action === 'approve' ? (
          <div className="rounded-lg border bg-muted/30 p-4 text-sm leading-6">
            You are marking this draft approved. This action only updates its
            persisted status; no email, chat message, or other customer
            communication will be sent.
          </div>
        ) : (
          <div className="space-y-2">
            <Label htmlFor="rejection-reason">Reason (optional)</Label>
            <Textarea
              id="rejection-reason"
              maxLength={1000}
              onChange={(event) => setReason(event.target.value)}
              placeholder="Add context for the support team"
              value={reason}
            />
            <p className="text-right text-xs text-muted-foreground">
              {reason.length}/1000
            </p>
          </div>
        )}

        <DialogFooter className="sm:justify-between">
          {action === 'review' ? (
            <>
              <Button
                onClick={() => setAction('reject')}
                disabled={draft.status !== 'pending_approval'}
                variant="outline"
              >
                <XCircle aria-hidden="true" className="size-4" />
                Reject
              </Button>
              <Button
                onClick={() => setAction('approve')}
                disabled={draft.status !== 'pending_approval'}
              >
                <CheckCircle2 aria-hidden="true" className="size-4" />
                Approve draft
              </Button>
            </>
          ) : (
            <>
              <Button
                disabled={saving}
                onClick={() => setAction('review')}
                variant="outline"
              >
                Back to review
              </Button>
              <Button
                disabled={saving}
                onClick={() => void confirmAction()}
                variant={action === 'reject' ? 'destructive' : 'default'}
              >
                {saving
                  ? 'Saving…'
                  : action === 'approve'
                    ? 'Confirm approval'
                    : 'Confirm rejection'}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
