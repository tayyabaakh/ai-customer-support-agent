import { ArrowLeft, CircleHelp } from 'lucide-react';
import { Link } from 'react-router-dom';

import { Button } from '@/components/ui/button';

export function NotFoundPage() {
  return (
    <main className="grid min-h-[calc(100vh-7rem)] place-items-center px-6 py-12">
      <div className="max-w-md text-center">
        <span className="mx-auto mb-5 grid size-12 place-items-center rounded-2xl bg-muted text-muted-foreground">
          <CircleHelp aria-hidden="true" className="size-6" />
        </span>
        <p className="text-sm font-semibold text-primary">404 — Page not found</p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">
          This page isn’t in your workspace
        </h1>
        <p className="mt-2 text-sm leading-6 text-muted-foreground">
          The link may be incorrect, or the page may have moved.
        </p>
        <Button asChild className="mt-6">
          <Link to="/">
            <ArrowLeft className="size-4" />
            Return to dashboard
          </Link>
        </Button>
      </div>
    </main>
  );
}
