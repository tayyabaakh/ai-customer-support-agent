import { apiClient } from '@/api/client';
import type { AuthenticatedUser, LoginResponse } from '@/types/api';

export interface LoginPayload {
  email: string;
  password: string;
}

export const authApi = {
  login(payload: LoginPayload) {
    return apiClient.post<LoginResponse>('/auth/login', payload);
  },
  me() {
    return apiClient.get<AuthenticatedUser>('/auth/me');
  },
};
