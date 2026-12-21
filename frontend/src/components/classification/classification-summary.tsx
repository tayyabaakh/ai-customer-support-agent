import { useState } from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  BrainCircuit,
  LoaderCircle,
  Sparkles,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { toast } from 'sonner';

import { getApiErrorMessage } from '@/api/client';
import { draftsApi } from '@/api/drafts.api';
import { StatusBadge } from '@/components/shared/status-badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Progress } from '@/components/ui/progress';
import { formatDate, humanize } from '@/lib/format';
import type { Classification } from '@/types/api';

export function ClassificationSummary({
  classification,
}: {
  classification: Classification;
}) {
  const [generating, setGenerating] = useState(false);
  const [generatedForClassificationId, setGeneratedForClassificationId] =
    useState<number | null>(null);

  async function generateResponseDraft() {
    if (generating) return;
    setGenerating(true);
    try {
      const { data } = await draftsApi.generate(classification.ticket_id);
      setGeneratedForClassificationId(classification.id);
      toast.success(
        `Response draft #${data.id} generated and saved for human review.`,
      );
    } catch (error) {
      toast.error(
        getApiErrorMessage(
          error,
          'The response draft could not be generated.',
        ),
      );
    } finally {
      setGenerating(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="border-b pb-4">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="grid size-9 place-items-center rounded-lg bg-blue-50 text-primary">
                <BrainCircuit aria-hidden="true" className="size-[18px]" />
              </div>
              <div>
                <CardTitle>Classification result</CardTitle>
                <p className="mt-1 text-xs text-muted-foreground">
                  {formatDate(classification.created_at)} · {classification.model_name} ·{' '}
                  {classification.prompt_version}
                </p>
                <span className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Sparkles aria-hidden="true" className="size-3.5 text-primary" />
                  AI-assisted · review before acting
                </span>
              </div>
            </div>
            <div className="flex flex-wrap gap-2 sm:justify-end">
              <Button
                disabled={generating}
                onClick={() => void generateResponseDraft()}
                size="sm"
              >
                {generating ? (
                  <LoaderCircle
                    aria-hidden="true"
                    className="size-4 animate-spin"
                  />
                ) : (
                  <Sparkles aria-hidden="true" className="size-4" />
                )}
                {generating ? 'Generating draft…' : 'Generate Response Draft'}
              </Button>
              {generatedForClassificationId === classification.id ? (
                <Button asChild size="sm" variant="outline">
                  <Link to="/approvals">
                    Response Approvals
                    <ArrowUpRight aria-hidden="true" className="size-4" />
                  </Link>
                </Button>
              ) : null}
            </div>
          </div>
        </CardHeader>
        <CardContent className="pt-5">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <ClassificationField label="Intent" value={humanize(classification.intent)} />
            <ClassificationField
              label="Category"
              value={humanize(classification.category)}
            />
            <div className="space-y-2">
              <p className="text-xs text-muted-foreground">Sentiment</p>
              <StatusBadge value={classification.sentiment} />
            </div>
            <div className="space-y-2">
              <p className="text-xs text-muted-foreground">Urgency</p>
              <StatusBadge value={classification.urgency} />
            </div>
          </div>
          <div className="mt-6 grid gap-6 border-t pt-5 md:grid-cols-[minmax(0,1fr)_220px]">
            <div>
              <p className="text-xs font-medium text-muted-foreground">
                Evidence summary
              </p>
              <p className="mt-2 text-sm leading-6">
                {classification.reasoning_summary}
              </p>
            </div>
            <div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-muted-foreground">Confidence</span>
                <span className="font-semibold">
                  {Math.round(classification.confidence * 100)}%
                </span>
              </div>
              <Progress
                aria-label={`Classification confidence ${Math.round(classification.confidence * 100)} percent`}
                className="mt-2 h-2"
                value={classification.confidence * 100}
              />
              <div className="mt-4 flex items-center justify-between">
                <span className="text-xs text-muted-foreground">Priority</span>
                <StatusBadge value={classification.priority} />
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Suggested next step</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex gap-3 rounded-lg bg-blue-50/70 p-4 text-sm leading-6 text-slate-700">
              <Sparkles
                aria-hidden="true"
                className="mt-1 size-4 shrink-0 text-primary"
              />
              <p>{classification.suggested_action}</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Extracted entities</CardTitle>
          </CardHeader>
          <CardContent>
            {classification.extracted_entities.length ? (
              <div className="flex flex-wrap gap-2">
                {classification.extracted_entities.map((entity, index) => (
                  <div
                    className="flex max-w-full items-center gap-2 rounded-lg border bg-background px-3 py-2 text-xs"
                    key={`${entity.name}-${entity.value}-${index}`}
                  >
                    <span className="text-muted-foreground">
                      {humanize(entity.name)}
                    </span>
                    <span className="truncate font-medium">{entity.value}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="py-2 text-sm text-muted-foreground">
                No explicit entities were extracted.
              </p>
            )}
          </CardContent>
        </Card>
      </div>
      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <AlertTriangle aria-hidden="true" className="size-3.5" />
        AI classifications can be incorrect. Use your judgment and verify ticket
        details before taking action.
      </p>
    </div>
  );
}

function ClassificationField({ label, value }: { label: string; value: string }) {
  return (
    <div className="space-y-1.5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-sm font-semibold">{value}</p>
    </div>
  );
}
