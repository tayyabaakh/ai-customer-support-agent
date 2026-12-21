import { apiClient } from '@/api/client';
import type { DraftPage, ResponseDraft } from '@/types/api';

export const draftsApi = {
  list(ticketId: number, limit = 20, offset = 0) {
    return apiClient.get<DraftPage>(`/tickets/${ticketId}/drafts`, {
      params: { limit, offset },
    });
  },
  get(ticketId: number, draftId: number) {
    return apiClient.get<ResponseDraft>(
      `/tickets/${ticketId}/drafts/${draftId}`,
    );
  },
  generate(ticketId: number) {
    return apiClient.post<ResponseDraft>(
      `/tickets/${ticketId}/draft-response`,
      undefined,
      { timeout: 240_000 },
    );
  },
  approve(ticketId: number, draftId: number) {
    return apiClient.post<ResponseDraft>(
      `/tickets/${ticketId}/drafts/${draftId}/approve`,
      {},
    );
  },
  reject(ticketId: number, draftId: number, reason?: string) {
    return apiClient.post<ResponseDraft>(
      `/tickets/${ticketId}/drafts/${draftId}/reject`,
      reason ? { reason } : {},
    );
  },
};
