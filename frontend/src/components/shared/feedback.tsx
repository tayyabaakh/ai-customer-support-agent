import type { ReactNode } from 'react';
import { AlertCircle, Inbox, LoaderCircle } from 'lucide-react';

import { Button } from '@/components/ui/button';

export function LoadingState({ label = 'Loading workspace' }: { label?: string }) {
  return (
    <div className="flex min-h-48 items-center justify-center gap-3 text-sm text-muted-foreground">
      <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      className="flex flex-col items-center gap-3 rounded-xl border border-destructive/20 bg-destructive/5 px-6 py-10 text-center"
      role="alert"
    >
      <AlertCircle aria-hidden="true" className="size-5 text-destructive" />
      <p className="max-w-xl text-sm text-foreground">{message}</p>
      {onRetry ? (
        <Button onClick={onRetry} size="sm" variant="outline">
          Try again
        </Button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex min-h-52 flex-col items-center justify-center gap-2 rounded-xl border border-dashed bg-card px-6 py-10 text-center">
      <Inbox aria-hidden="true" className="mb-1 size-5 text-muted-foreground" />
      <h3 className="text-sm font-semibold">{title}</h3>
      <p className="max-w-md text-sm text-muted-foreground">{description}</p>
      {action ? <div className="pt-3">{action}</div> : null}
    </div>
  );
}
