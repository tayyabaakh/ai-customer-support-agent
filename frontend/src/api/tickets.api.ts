import { apiClient } from '@/api/client';
import type {
  Ticket,
  TicketCreateRequest,
  TicketPage,
  TicketUpdateRequest,
} from '@/types/api';

export interface TicketListParams {
  limit?: number;
  offset?: number;
}

export const ticketsApi = {
  list(params: TicketListParams = {}) {
    return apiClient.get<TicketPage>('/tickets', { params });
  },
  get(ticketId: number) {
    return apiClient.get<Ticket>(`/tickets/${ticketId}`);
  },
  create(payload: TicketCreateRequest) {
    return apiClient.post<Ticket>('/tickets', payload);
  },
  update(ticketId: number, payload: TicketUpdateRequest) {
    return apiClient.patch<Ticket>(`/tickets/${ticketId}`, payload);
  },
};
