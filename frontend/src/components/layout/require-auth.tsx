import { useEffect, useState } from 'react';
import { Navigate, Outlet } from 'react-router-dom';

import { authApi } from '@/api/auth.api';
import { getApiErrorMessage, getHttpStatus } from '@/api/client';
import { ErrorState, LoadingState } from '@/components/shared/feedback';
import { useAuthStore } from '@/stores/auth-store';

export function RequireAuth() {
  const token = useAuthStore((state) => state.token);
  const user = useAuthStore((state) => state.user);
  const hydrated = useAuthStore((state) => state.hydrated);
  const setUser = useAuthStore((state) => state.setUser);
  const clearSession = useAuthStore((state) => state.clearSession);
  const [attempt, setAttempt] = useState(0);
  const [profileError, setProfileError] = useState<string | null>(null);

  useEffect(() => {
    if (!hydrated || !token || user) return;
    let active = true;
    authApi
      .me()
      .then(({ data }) => {
        if (active) {
          setUser(data);
          setProfileError(null);
        }
      })
      .catch((error: unknown) => {
        if (!active) return;
        if (getHttpStatus(error) === 401) {
          clearSession();
        } else {
          setProfileError(
            getApiErrorMessage(error, 'Unable to verify your staff session.'),
          );
        }
      });
    return () => {
      active = false;
    };
  }, [attempt, clearSession, hydrated, setUser, token, user]);

  const checking = hydrated && Boolean(token) && !user && !profileError;

  if (!hydrated) return <LoadingState label="Restoring your session" />;
  if (!token) return <Navigate to="/login" replace />;
  if (user) return <Outlet />;
  if (checking) return <LoadingState label="Verifying your staff session" />;
  if (profileError) {
    return (
      <div className="mx-auto flex min-h-screen max-w-2xl items-center px-6">
        <ErrorState
          message={profileError}
          onRetry={() => {
            setProfileError(null);
            setAttempt((value) => value + 1);
          }}
        />
      </div>
    );
  }
  return <Navigate to="/login" replace />;
}
