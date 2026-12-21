import { apiClient } from '@/api/client';
import type { Classification, ClassificationPage } from '@/types/api';

export const classificationApi = {
  list(ticketId: number, limit = 20, offset = 0) {
    return apiClient.get<ClassificationPage>(
      `/tickets/${ticketId}/classifications`,
      { params: { limit, offset } },
    );
  },
  run(ticketId: number) {
    return apiClient.post<Classification>(
      `/tickets/${ticketId}/classify`,
      undefined,
      { timeout: 120_000 },
    );
  },
};
