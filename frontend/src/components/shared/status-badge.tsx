import { Badge } from '@/components/ui/badge';
import { humanize } from '@/lib/format';
import { cn } from '@/lib/utils';

const TONES: Record<string, string> = {
  open: 'border-blue-200 bg-blue-50 text-blue-700',
  in_progress: 'border-indigo-200 bg-indigo-50 text-indigo-700',
  waiting: 'border-amber-200 bg-amber-50 text-amber-800',
  resolved: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  closed: 'border-slate-200 bg-slate-100 text-slate-600',
  low: 'border-slate-200 bg-slate-50 text-slate-600',
  medium: 'border-blue-200 bg-blue-50 text-blue-700',
  high: 'border-orange-200 bg-orange-50 text-orange-800',
  urgent: 'border-rose-200 bg-rose-50 text-rose-700',
  pending_approval: 'border-amber-200 bg-amber-50 text-amber-800',
  approved: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  rejected: 'border-rose-200 bg-rose-50 text-rose-700',
  positive: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  negative: 'border-rose-200 bg-rose-50 text-rose-700',
  neutral: 'border-slate-200 bg-slate-50 text-slate-600',
  mixed: 'border-violet-200 bg-violet-50 text-violet-700',
  critical: 'border-rose-200 bg-rose-50 text-rose-700',
  completed: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  processing: 'border-blue-200 bg-blue-50 text-blue-700',
  failed: 'border-rose-200 bg-rose-50 text-rose-700',
  pending: 'border-slate-200 bg-slate-50 text-slate-600',
  answerable: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  insufficient_information: 'border-amber-200 bg-amber-50 text-amber-800',
};

export function StatusBadge({
  value,
  className,
}: {
  value: string;
  className?: string;
}) {
  return (
    <Badge
      className={cn(
        'border font-medium capitalize shadow-none',
        TONES[value] ?? 'border-slate-200 bg-slate-50 text-slate-700',
        className,
      )}
      variant="outline"
    >
      {humanize(value)}
    </Badge>
  );
}
