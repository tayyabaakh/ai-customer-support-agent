import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import type { AuthenticatedUser } from '@/types/api';

interface AuthState {
  token: string | null;
  user: AuthenticatedUser | null;
  hydrated: boolean;
  setToken: (token: string) => void;
  setUser: (user: AuthenticatedUser) => void;
  setHydrated: (hydrated: boolean) => void;
  clearSession: () => void;
}

type PersistedAuthState = Pick<AuthState, 'token'>;

export const useAuthStore = create<AuthState>()(
  persist<AuthState, [], [], PersistedAuthState>(
    (set) => ({
      token: null,
      user: null,
      hydrated: false,
      setToken: (token) => set({ token }),
      setUser: (user) => set({ user }),
      setHydrated: (hydrated) => set({ hydrated }),
      clearSession: () => set({ token: null, user: null }),
    }),
    {
      name: 'support-agent-session',
      storage: createJSONStorage(() => window.sessionStorage),
      partialize: (state) => ({ token: state.token }),
      onRehydrateStorage: () => (state) => state?.setHydrated(true),
    },
  ),
);
