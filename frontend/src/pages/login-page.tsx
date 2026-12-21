import { useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { ArrowRight, Eye, EyeOff, Headset, ShieldCheck } from 'lucide-react';
import { useForm } from 'react-hook-form';
import { Navigate, useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { z } from 'zod';

import { authApi } from '@/api/auth.api';
import { getApiErrorMessage } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useAuthStore } from '@/stores/auth-store';

const loginSchema = z.object({
  email: z.email('Enter a valid work email.'),
  password: z.string().min(1, 'Enter your password.'),
});

type LoginValues = z.infer<typeof loginSchema>;

export function LoginPage() {
  const navigate = useNavigate();
  const token = useAuthStore((state) => state.token);
  const setToken = useAuthStore((state) => state.setToken);
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '' },
  });

  if (token) return <Navigate to="/" replace />;

  async function onSubmit(values: LoginValues) {
    setSubmitting(true);
    try {
      const { data } = await authApi.login(values);
      setToken(data.access_token);
      toast.success('Signed in successfully.');
      navigate('/', { replace: true });
    } catch (error) {
      toast.error(getApiErrorMessage(error, 'We could not sign you in.'));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="grid min-h-screen bg-white lg:grid-cols-[minmax(0,1.05fr)_minmax(430px,0.95fr)]">
      <section className="relative hidden overflow-hidden bg-sidebar px-12 py-10 text-sidebar-foreground lg:flex lg:flex-col lg:justify-between xl:px-20">
        <div className="relative z-10 flex items-center gap-3">
          <div className="grid size-10 place-items-center rounded-xl bg-sidebar-primary text-sidebar-primary-foreground">
            <Headset aria-hidden="true" className="size-5" />
          </div>
          <span className="text-sm font-semibold tracking-wide">Northstar Support</span>
        </div>
        <div className="relative z-10 max-w-xl pb-16">
          <p className="mb-5 text-xs font-semibold tracking-[0.18em] text-blue-200 uppercase">
            Support operations
          </p>
          <h1 className="text-4xl leading-tight font-semibold tracking-tight xl:text-5xl">
            Better context.
            <br />
            Thoughtful resolutions.
          </h1>
          <p className="mt-5 max-w-lg text-base leading-7 text-slate-300">
            One calm workspace for your team to understand customer issues,
            review AI assistance, and make the final call.
          </p>
          <div className="mt-10 flex items-center gap-3 rounded-xl border border-white/10 bg-white/5 px-4 py-3.5">
            <ShieldCheck className="size-5 shrink-0 text-blue-200" />
            <p className="text-sm text-slate-200">
              AI drafts stay in human review until a teammate decides.
            </p>
          </div>
        </div>
        <p className="relative z-10 text-xs text-slate-400">
          Internal staff access only
        </p>
        <div aria-hidden="true" className="login-orbit login-orbit-one" />
        <div aria-hidden="true" className="login-orbit login-orbit-two" />
      </section>

      <section className="flex items-center justify-center px-6 py-12 sm:px-10">
        <div className="w-full max-w-[410px]">
          <div className="mb-9 flex items-center gap-3 lg:hidden">
            <div className="grid size-10 place-items-center rounded-xl bg-primary text-primary-foreground">
              <Headset aria-hidden="true" className="size-5" />
            </div>
            <span className="text-sm font-semibold">Northstar Support</span>
          </div>
          <p className="mb-2 text-sm font-medium text-primary">Welcome back</p>
          <h2 className="text-3xl font-semibold tracking-tight">Sign in to your workspace</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Use your provisioned staff account to continue.
          </p>

          <form className="mt-8 space-y-5" onSubmit={handleSubmit(onSubmit)} noValidate>
            <div className="space-y-2">
              <Label htmlFor="email">Work email</Label>
              <Input
                autoComplete="username"
                id="email"
                inputMode="email"
                placeholder="name@company.com"
                type="email"
                aria-invalid={Boolean(errors.email)}
                {...register('email')}
              />
              {errors.email ? (
                <p className="text-xs text-destructive">{errors.email.message}</p>
              ) : null}
            </div>

            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <div className="relative">
                <Input
                  autoComplete="current-password"
                  className="pr-11"
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  aria-invalid={Boolean(errors.password)}
                  {...register('password')}
                />
                <button
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute inset-y-0 right-0 grid w-11 place-items-center text-muted-foreground hover:text-foreground"
                  onClick={() => setShowPassword((value) => !value)}
                  type="button"
                >
                  {showPassword ? (
                    <EyeOff aria-hidden="true" className="size-4" />
                  ) : (
                    <Eye aria-hidden="true" className="size-4" />
                  )}
                </button>
              </div>
              {errors.password ? (
                <p className="text-xs text-destructive">{errors.password.message}</p>
              ) : null}
            </div>

            <Button className="h-10 w-full" disabled={submitting} type="submit">
              {submitting ? 'Signing in…' : 'Sign in'}
              {!submitting ? <ArrowRight aria-hidden="true" className="size-4" /> : null}
            </Button>
          </form>

          <p className="mt-6 text-center text-xs leading-5 text-muted-foreground">
            Staff access is provisioned by your administrator. Public registration
            is not available.
          </p>
        </div>
      </section>
    </main>
  );
}
