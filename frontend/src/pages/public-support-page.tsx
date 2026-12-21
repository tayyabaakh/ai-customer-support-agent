import { zodResolver } from '@hookform/resolvers/zod';
import { CheckCircle2, Headset, LoaderCircle, Send } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import {
  createSubmissionId,
  submitWebsiteSupport,
  SupportIntakeError,
  type WebsiteSupportResponse,
  type WebsiteSupportSubmission,
} from '@/api/support-intake.api';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';

const supportFormSchema = z.object({
  full_name: z
    .string()
    .trim()
    .min(1, 'Enter your name.')
    .max(255, 'Name must be 255 characters or fewer.'),
  email: z
    .string()
    .trim()
    .max(320, 'Email must be 320 characters or fewer.')
    .pipe(z.email('Enter a valid email address.')),
  phone: z.string().trim().max(50, 'Phone must be 50 characters or fewer.'),
  subject: z
    .string()
    .trim()
    .min(1, 'Enter a subject.')
    .max(500, 'Subject must be 500 characters or fewer.'),
  description: z
    .string()
    .trim()
    .min(1, 'Describe how we can help.')
    .max(10_000, 'Description must be 10,000 characters or fewer.'),
});

type SupportFormValues = z.infer<typeof supportFormSchema>;

const initialValues: SupportFormValues = {
  full_name: '',
  email: '',
  phone: '',
  subject: '',
  description: '',
};

export function PublicSupportPage() {
  const [submitting, setSubmitting] = useState(false);
  const [retryPayload, setRetryPayload] =
    useState<WebsiteSupportSubmission | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [result, setResult] = useState<WebsiteSupportResponse | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<SupportFormValues>({
    resolver: zodResolver(supportFormSchema),
    defaultValues: initialValues,
  });

  async function sendSubmission(payload: WebsiteSupportSubmission) {
    if (submitting) return;
    setSubmitting(true);
    setRequestError(null);
    try {
      const response = await submitWebsiteSupport(payload);
      setRetryPayload(null);
      setResult(response);
    } catch (error) {
      const failure =
        error instanceof SupportIntakeError
          ? error
          : new SupportIntakeError(
              'We could not confirm whether your request was received. Retry this same request.',
              true,
            );
      setRequestError(failure.message);
      setRetryPayload(failure.retryable ? payload : null);
    } finally {
      setSubmitting(false);
    }
  }

  async function submit(values: SupportFormValues) {
    if (submitting) return;
    setRequestError(null);

    let payload: WebsiteSupportSubmission;
    try {
      payload = {
        submission_id: createSubmissionId(),
        full_name: values.full_name,
        email: values.email.toLowerCase(),
        ...(values.phone ? { phone: values.phone } : {}),
        subject: values.subject,
        description: values.description,
      };
    } catch {
      setRequestError('Secure submission IDs are unavailable in this browser.');
      return;
    }

    setRetryPayload(payload);
    await sendSubmission(payload);
  }

  function startAnotherRequest() {
    setResult(null);
    setRequestError(null);
    setRetryPayload(null);
    reset(initialValues);
  }

  if (result) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-background px-4 py-10">
        <Card className="w-full max-w-xl">
          <CardHeader className="items-center text-center">
            <span className="mb-2 grid size-12 place-items-center rounded-full bg-emerald-50 text-emerald-700">
              <CheckCircle2 aria-hidden="true" className="size-6" />
            </span>
            <CardTitle>Request received</CardTitle>
            <CardDescription>
              A support teammate will review your request. No response has been
              sent yet.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-center">
            <p className="rounded-lg bg-muted/50 px-4 py-3 text-sm">
              Ticket number{' '}
              <span className="font-semibold text-primary">
                {result.ticket_number}
              </span>
            </p>
            <Button onClick={startAnotherRequest} variant="outline">
              Submit another request
            </Button>
          </CardContent>
        </Card>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-background px-4 py-10 sm:px-6 sm:py-14">
      <div className="mx-auto max-w-2xl">
        <header className="mb-7 flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-xl bg-primary text-primary-foreground">
            <Headset aria-hidden="true" className="size-5" />
          </span>
          <div>
            <p className="text-sm font-semibold">Northstar Support</p>
            <p className="text-xs text-muted-foreground">Customer help</p>
          </div>
        </header>

        <Card>
          <CardHeader>
            <CardTitle className="text-2xl">How can we help?</CardTitle>
            <CardDescription>
              Send our support team a message. Fields marked required must be
              completed.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {requestError ? (
              <p
                className="mb-5 rounded-lg border border-destructive/20 bg-destructive/5 px-4 py-3 text-sm text-foreground"
                role="alert"
              >
                {requestError}
              </p>
            ) : null}
            {retryPayload && !submitting ? (
              <p className="mb-5 rounded-lg border border-blue-100 bg-blue-50/70 px-4 py-3 text-sm text-blue-900">
                Retry sends the same submission ID and details to avoid creating
                a duplicate ticket.
              </p>
            ) : null}

            <form
              className="space-y-5"
              onSubmit={handleSubmit(submit)}
              noValidate
            >
              <div className="grid gap-5 sm:grid-cols-2">
                <FormField
                  error={errors.full_name?.message}
                  htmlFor="support-full-name"
                  label="Full name"
                  required
                >
                  <Input
                    autoComplete="name"
                    disabled={submitting || Boolean(retryPayload)}
                    id="support-full-name"
                    maxLength={255}
                    placeholder="Your name"
                    {...register('full_name')}
                    aria-invalid={Boolean(errors.full_name)}
                  />
                </FormField>
                <FormField
                  error={errors.email?.message}
                  htmlFor="support-email"
                  label="Email"
                  required
                >
                  <Input
                    autoComplete="email"
                    disabled={submitting || Boolean(retryPayload)}
                    id="support-email"
                    inputMode="email"
                    maxLength={320}
                    placeholder="you@example.com"
                    type="email"
                    {...register('email')}
                    aria-invalid={Boolean(errors.email)}
                  />
                </FormField>
              </div>

              <FormField
                error={errors.phone?.message}
                htmlFor="support-phone"
                label="Phone"
              >
                <Input
                  autoComplete="tel"
                  disabled={submitting || Boolean(retryPayload)}
                  id="support-phone"
                  inputMode="tel"
                  maxLength={50}
                  placeholder="Optional"
                  {...register('phone')}
                  aria-invalid={Boolean(errors.phone)}
                />
              </FormField>

              <FormField
                error={errors.subject?.message}
                htmlFor="support-subject"
                label="Subject"
                required
              >
                <Input
                  disabled={submitting || Boolean(retryPayload)}
                  id="support-subject"
                  maxLength={500}
                  {...register('subject')}
                  aria-invalid={Boolean(errors.subject)}
                />
              </FormField>

              <FormField
                error={errors.description?.message}
                htmlFor="support-description"
                label="How can we help?"
                required
              >
                <Textarea
                  className="min-h-36 resize-y"
                  disabled={submitting || Boolean(retryPayload)}
                  id="support-description"
                  maxLength={10_000}
                  placeholder="Include any details that will help us understand your request."
                  {...register('description')}
                  aria-invalid={Boolean(errors.description)}
                />
                <p className="text-right text-xs text-muted-foreground">
                  Maximum 10,000 characters
                </p>
              </FormField>

              <div className="flex flex-col gap-3 border-t pt-5 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-xs leading-5 text-muted-foreground">
                  Your information will be used to review and respond to this
                  support request.
                </p>
                {retryPayload ? (
                  <Button
                    disabled={submitting}
                    onClick={() => void sendSubmission(retryPayload)}
                    type="button"
                  >
                    {submitting ? (
                      <LoaderCircle
                        aria-hidden="true"
                        className="size-4 animate-spin"
                      />
                    ) : (
                      <Send aria-hidden="true" className="size-4" />
                    )}
                    {submitting ? 'Sending…' : 'Retry submission'}
                  </Button>
                ) : (
                  <Button disabled={submitting} type="submit">
                    {submitting ? (
                      <LoaderCircle
                        aria-hidden="true"
                        className="size-4 animate-spin"
                      />
                    ) : (
                      <Send aria-hidden="true" className="size-4" />
                    )}
                    {submitting ? 'Sending…' : 'Submit request'}
                  </Button>
                )}
              </div>
            </form>
          </CardContent>
        </Card>
        <p className="mt-5 text-center text-xs text-muted-foreground">
          Please do not include passwords or payment card details.
        </p>
      </div>
    </main>
  );
}

function FormField({
  htmlFor,
  label,
  required = false,
  error,
  children,
}: {
  htmlFor: string;
  label: string;
  required?: boolean;
  error?: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-2">
      <Label htmlFor={htmlFor}>
        {label}
        {required ? <span className="ml-1 text-destructive">*</span> : null}
      </Label>
      {children}
      {error ? (
        <p className="text-xs text-destructive" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}
