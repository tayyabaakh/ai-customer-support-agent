import { useCallback, useEffect, useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import {
  FileText,
  LoaderCircle,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react';
import { useForm } from 'react-hook-form';
import { toast } from 'sonner';
import { z } from 'zod';

import { getApiErrorMessage } from '@/api/client';
import { knowledgeApi } from '@/api/knowledge.api';
import {
  ErrorState,
  EmptyState,
  LoadingState,
} from '@/components/shared/feedback';
import { PageHeader } from '@/components/shared/page-header';
import { StatusBadge } from '@/components/shared/status-badge';
import { Badge } from '@/components/ui/badge';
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
import { Progress } from '@/components/ui/progress';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { Textarea } from '@/components/ui/textarea';
import { formatBytes, formatDate } from '@/lib/format';
import { useAuthStore } from '@/stores/auth-store';
import type {
  KnowledgeAnswerResponse,
  KnowledgeDocument,
  KnowledgeDocumentPage,
  KnowledgeSearchResponse,
} from '@/types/api';

const knowledgeQuerySchema = z.object({
  query: z.string().trim().min(1, 'Enter a question or search phrase.').max(2000),
  resultCount: z.string().regex(/^(?:[1-9]|1\d|20)$/),
});

type KnowledgeQueryValues = z.infer<typeof knowledgeQuerySchema>;
type KnowledgeMode = 'search' | 'answer';

export function KnowledgePage() {
  const isAdmin = useAuthStore((state) => state.user?.role === 'admin');
  const [tab, setTab] = useState<'search' | 'documents'>('search');

  return (
    <section>
      <PageHeader
        description="Search approved company materials and manage the source documents that ground AI assistance."
        eyebrow="Company knowledge"
        title="Knowledge base"
      />
      <div aria-label="Knowledge base sections" className="mb-5 flex gap-1 border-b" role="tablist">
        <button
          aria-selected={tab === 'search'}
          className={`border-b-2 px-4 py-2.5 text-sm font-medium ${
            tab === 'search'
              ? 'border-primary text-primary'
              : 'border-transparent text-muted-foreground hover:text-foreground'
          }`}
          onClick={() => setTab('search')}
          role="tab"
          type="button"
        >
          Search knowledge
        </button>
        {isAdmin ? (
          <button
            aria-selected={tab === 'documents'}
            className={`border-b-2 px-4 py-2.5 text-sm font-medium ${
              tab === 'documents'
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground'
            }`}
            onClick={() => setTab('documents')}
            role="tab"
            type="button"
          >
            Documents
          </button>
        ) : null}
      </div>
      {tab === 'documents' && isAdmin ? (
        <DocumentManager />
      ) : (
        <KnowledgeSearch />
      )}
    </section>
  );
}

function KnowledgeSearch() {
  const [mode, setMode] = useState<KnowledgeMode>('search');
  const [searchResults, setSearchResults] =
    useState<KnowledgeSearchResponse | null>(null);
  const [answer, setAnswer] = useState<KnowledgeAnswerResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<KnowledgeQueryValues>({
    resolver: zodResolver(knowledgeQuerySchema),
    defaultValues: { query: '', resultCount: '5' },
  });

  async function submit(values: KnowledgeQueryValues) {
    setLoading(true);
    setError(null);
    setSearchResults(null);
    setAnswer(null);
    try {
      if (mode === 'search') {
        const { data } = await knowledgeApi.search(
          values.query,
          Number(values.resultCount),
        );
        setSearchResults(data);
      } else {
        const { data } = await knowledgeApi.answer(
          values.query,
          Number(values.resultCount),
        );
        setAnswer(data);
      }
    } catch (requestError) {
      setError(
        getApiErrorMessage(
          requestError,
          mode === 'answer'
            ? 'A grounded answer could not be generated.'
            : 'Knowledge search could not be completed.',
        ),
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(300px,0.75fr)_minmax(0,1.25fr)]">
      <Card className="h-fit">
        <CardHeader>
          <CardTitle>Find reliable context</CardTitle>
          <p className="text-sm text-muted-foreground">
            Search source passages or ask for an answer grounded in active
            company documents.
          </p>
        </CardHeader>
        <CardContent>
          <div className="mb-4 grid grid-cols-2 gap-2 rounded-lg bg-muted p-1">
            <button
              aria-pressed={mode === 'search'}
              className={`rounded-md px-3 py-2 text-xs font-medium ${
                mode === 'search' ? 'bg-white text-foreground shadow-sm' : 'text-muted-foreground'
              }`}
              onClick={() => setMode('search')}
              type="button"
            >
              Search passages
            </button>
            <button
              aria-pressed={mode === 'answer'}
              className={`rounded-md px-3 py-2 text-xs font-medium ${
                mode === 'answer' ? 'bg-white text-foreground shadow-sm' : 'text-muted-foreground'
              }`}
              onClick={() => setMode('answer')}
              type="button"
            >
              Grounded answer
            </button>
          </div>
          <form className="space-y-4" onSubmit={handleSubmit(submit)} noValidate>
            <div className="space-y-2">
              <Label htmlFor="knowledge-query">
                {mode === 'answer' ? 'Question' : 'Search phrase'}
              </Label>
              <Textarea
                className="min-h-32 resize-y"
                id="knowledge-query"
                maxLength={2000}
                placeholder="Ask about a policy, product, or support process…"
                {...register('query')}
              />
              {errors.query ? (
                <p className="text-xs text-destructive">{errors.query.message}</p>
              ) : null}
              <p className="text-right text-[11px] text-muted-foreground">
                Up to 2,000 characters
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="result-count">Maximum source passages</Label>
              <select
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                id="result-count"
                {...register('resultCount')}
              >
                {[3, 5, 10, 15, 20].map((count) => (
                  <option key={count} value={count}>
                    {count} results
                  </option>
                ))}
              </select>
            </div>
            <Button className="w-full" disabled={loading} type="submit">
              {loading ? (
                <LoaderCircle className="size-4 animate-spin" />
              ) : mode === 'answer' ? (
                <Sparkles className="size-4" />
              ) : (
                <Search className="size-4" />
              )}
              {loading
                ? 'Searching…'
                : mode === 'answer'
                  ? 'Generate grounded answer'
                  : 'Search knowledge'}
            </Button>
          </form>
          <p className="mt-4 text-xs leading-5 text-muted-foreground">
            Retrieved passages are untrusted evidence. Verify important policy
            details before sharing them.
          </p>
        </CardContent>
      </Card>

      <div className="min-w-0">
        {loading ? (
          <LoadingState label="Retrieving knowledge" />
        ) : error ? (
          <ErrorState message={error} />
        ) : answer ? (
          <AnswerResult answer={answer} />
        ) : searchResults ? (
          <SearchResultList results={searchResults} />
        ) : (
          <div className="grid min-h-72 place-items-center rounded-xl border border-dashed bg-card px-8 py-12 text-center">
            <div>
              <span className="mx-auto mb-4 grid size-11 place-items-center rounded-xl bg-blue-50 text-primary">
                <Search className="size-5" />
              </span>
              <p className="text-sm font-semibold">Your sources will appear here</p>
              <p className="mt-1 max-w-sm text-xs leading-5 text-muted-foreground">
                Run a search to see relevant passages, or request a grounded
                answer with source references.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function AnswerResult({ answer }: { answer: KnowledgeAnswerResponse }) {
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="border-b pb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>Grounded answer</CardTitle>
            <Badge variant={answer.answerable ? 'secondary' : 'outline'}>
              {answer.answerable ? 'Evidence found' : 'Insufficient evidence'}
            </Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            Question: {answer.query}
          </p>
        </CardHeader>
        <CardContent className="pt-5">
          <p className="text-sm leading-7 whitespace-pre-wrap">{answer.answer}</p>
          <p className="mt-4 text-xs text-muted-foreground">
            Review this AI-generated answer and its sources before using it.
          </p>
        </CardContent>
      </Card>
      <SourceList sources={answer.sources} />
    </div>
  );
}

function SearchResultList({ results }: { results: KnowledgeSearchResponse }) {
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Retrieved passages</h2>
        <span className="text-xs text-muted-foreground">
          {results.number_of_results} result
          {results.number_of_results === 1 ? '' : 's'}
        </span>
      </div>
      {results.results.length ? (
        results.results.map((result, index) => (
          <Card key={`${result.document_id}-${result.chunk_index}-${index}`}>
            <CardContent className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-semibold">{result.document_name}</p>
                <span className="text-xs text-muted-foreground">
                  Match {Math.round(result.score * 100)}%
                </span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {result.original_filename}
                {result.page_numbers.length
                  ? ` · Pages ${result.page_numbers.join(', ')}`
                  : result.page_number
                    ? ` · Page ${result.page_number}`
                    : ''}
              </p>
              <p className="mt-3 text-sm leading-6 whitespace-pre-wrap">
                {result.text}
              </p>
            </CardContent>
          </Card>
        ))
      ) : (
        <EmptyState
          title="No matching passages"
          description="Try a different phrase or ask a more specific question."
        />
      )}
    </div>
  );
}

function SourceList({
  sources,
}: {
  sources: KnowledgeAnswerResponse['sources'];
}) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-sm">Sources ({sources.length})</CardTitle>
      </CardHeader>
      <CardContent>
        {sources.length ? (
          <div className="space-y-2">
            {sources.map((source) => (
              <div
                className="flex items-start gap-3 rounded-lg border p-3"
                key={`${source.document_id}-${source.chunk_index}`}
              >
                <FileText className="mt-0.5 size-4 shrink-0 text-primary" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {source.document_name}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {source.original_filename ?? 'Source file unavailable'}
                    {source.page_numbers.length
                      ? ` · Pages ${source.page_numbers.join(', ')}`
                      : source.page_number
                        ? ` · Page ${source.page_number}`
                        : ''}
                  </p>
                </div>
                <span className="text-xs text-muted-foreground">
                  {Math.round(source.score * 100)}%
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            No knowledge sources were returned.
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function DocumentManager() {
  const [page, setPage] = useState<KnowledgeDocumentPage | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const limit = 20;

  const loadDocuments = useCallback(async () => {
    try {
      const { data } = await knowledgeApi.listDocuments(
        limit,
        pageIndex * limit,
      );
      setPage(data);
      setError(null);
    } catch (requestError) {
      setError(
        getApiErrorMessage(
          requestError,
          'Could not load knowledge documents. Admin access is required.',
        ),
      );
    } finally {
      setLoading(false);
    }
  }, [pageIndex]);

  useEffect(() => {
    // The loader updates state only after the asynchronous API request settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadDocuments();
  }, [loadDocuments, refreshKey]);

  function changePage(nextPage: number) {
    setLoading(true);
    setError(null);
    setPageIndex(nextPage);
  }

  function refreshDocuments() {
    setLoading(true);
    setError(null);
    setRefreshKey((value) => value + 1);
  }

  const pageCount = page ? Math.max(1, Math.ceil(page.total / limit)) : 1;

  return (
    <section>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Registered documents</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            PDF, DOCX, and TXT · scanned PDF OCR is not supported
          </p>
        </div>
        <UploadDocumentDialog
          onOpenChange={setUploadOpen}
          onUploaded={() => {
            setLoading(true);
            setError(null);
            setPageIndex(0);
            setRefreshKey((value) => value + 1);
          }}
          open={uploadOpen}
        />
      </div>

      {loading ? (
        <LoadingState label="Loading knowledge documents" />
      ) : error ? (
        <ErrorState message={error} onRetry={refreshDocuments} />
      ) : page && page.items.length ? (
        <>
          <div className="overflow-hidden rounded-xl border bg-card">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/50 hover:bg-muted/50">
                  <TableHead className="pl-5">Document</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Version</TableHead>
                  <TableHead>Size</TableHead>
                  <TableHead className="pr-5">Added</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {page.items.map((document) => (
                  <TableRow key={document.id}>
                    <TableCell className="max-w-[360px] pl-5">
                      <p className="truncate text-sm font-medium">
                        {document.document_name}
                      </p>
                      <p className="mt-1 truncate text-xs text-muted-foreground">
                        {document.original_filename}
                      </p>
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline">{document.file_type.toUpperCase()}</Badge>
                    </TableCell>
                    <TableCell>
                      <StatusBadge value={document.ingestion_status} />
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {document.active_version ?? '—'}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {formatBytes(document.file_size)}
                    </TableCell>
                    <TableCell className="pr-5 text-xs text-muted-foreground">
                      {formatDate(document.created_at)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div className="mt-4 flex items-center justify-between">
            <span className="text-xs text-muted-foreground">
              {page.total} documents · Page {pageIndex + 1} of {pageCount}
            </span>
            <div className="flex gap-2">
              <Button
                disabled={pageIndex === 0 || loading}
                onClick={() => changePage(Math.max(0, pageIndex - 1))}
                size="sm"
                variant="outline"
              >
                Previous
              </Button>
              <Button
                disabled={pageIndex + 1 >= pageCount || loading}
                onClick={() => changePage(pageIndex + 1)}
                size="sm"
                variant="outline"
              >
                Next
              </Button>
            </div>
          </div>
        </>
      ) : (
        <EmptyState
          title="No documents registered"
          description="Upload approved company guidance to make it available to knowledge search and grounded drafts."
          action={
            <Button onClick={() => setUploadOpen(true)}>
              <Upload className="size-4" />
              Upload document
            </Button>
          }
        />
      )}
    </section>
  );
}

function UploadDocumentDialog({
  open,
  onOpenChange,
  onUploaded,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUploaded: (document: KnowledgeDocument) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  async function upload() {
    if (!file) {
      setValidationError('Choose a PDF, DOCX, or TXT file.');
      return;
    }
    const extension = file.name.split('.').pop()?.toLowerCase();
    if (!extension || !['pdf', 'docx', 'txt'].includes(extension)) {
      setValidationError('Only PDF, DOCX, and TXT files are supported.');
      return;
    }
    if (file.size === 0) {
      setValidationError('The selected file is empty.');
      return;
    }
    setValidationError(null);
    setUploading(true);
    setProgress(0);
    try {
      const { data } = await knowledgeApi.uploadDocument(file, setProgress);
      onUploaded(data);
      toast.success(
        data.ingestion_status === 'completed'
          ? 'Document uploaded and processed.'
          : `Document registered with status: ${data.ingestion_status}.`,
      );
      onOpenChange(false);
      setFile(null);
    } catch (error) {
      toast.error(
        getApiErrorMessage(error, 'Document upload could not be completed.'),
      );
    } finally {
      setUploading(false);
    }
  }

  return (
    <Dialog
      onOpenChange={(nextOpen) => {
        if (!uploading) onOpenChange(nextOpen);
      }}
      open={open}
    >
      <DialogTrigger asChild>
        <Button>
          <Upload aria-hidden="true" className="size-4" />
          Upload document
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Upload knowledge document</DialogTitle>
          <DialogDescription>
            The backend accepts PDF, DOCX, and TXT. The configured server size
            limit applies (default 10 MiB). Scanned PDF OCR is not supported.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="knowledge-file">File</Label>
            <Input
              accept=".pdf,.docx,.txt,application/pdf,text/plain"
              disabled={uploading}
              id="knowledge-file"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setValidationError(null);
              }}
              type="file"
            />
            {file ? (
              <p className="text-xs text-muted-foreground">
                {file.name} · {formatBytes(file.size)}
              </p>
            ) : null}
            {validationError ? (
              <p className="text-xs text-destructive" role="alert">
                {validationError}
              </p>
            ) : null}
          </div>
          {uploading ? (
            <div aria-live="polite" className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span>Uploading and processing</span>
                <span>{progress}% uploaded</span>
              </div>
              <Progress value={progress} />
            </div>
          ) : null}
        </div>
        <DialogFooter>
          <Button
            disabled={uploading}
            onClick={() => onOpenChange(false)}
            type="button"
            variant="outline"
          >
            Cancel
          </Button>
          <Button disabled={uploading || !file} onClick={() => void upload()}>
            {uploading ? (
              <LoaderCircle className="size-4 animate-spin" />
            ) : (
              <Upload className="size-4" />
            )}
            {uploading ? 'Processing…' : 'Upload'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
