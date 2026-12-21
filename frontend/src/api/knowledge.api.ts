import { apiClient } from '@/api/client';
import type {
  KnowledgeAnswerResponse,
  KnowledgeDocument,
  KnowledgeDocumentPage,
  KnowledgeSearchResponse,
} from '@/types/api';

export const knowledgeApi = {
  listDocuments(limit = 20, offset = 0) {
    return apiClient.get<KnowledgeDocumentPage>('/knowledge/documents', {
      params: { limit, offset },
    });
  },
  getDocument(documentId: number) {
    return apiClient.get<KnowledgeDocument>(
      `/knowledge/documents/${documentId}`,
    );
  },
  uploadDocument(file: File, onUploadProgress?: (percent: number) => void) {
    const body = new FormData();
    body.append('file', file);
    return apiClient.post<KnowledgeDocument>(
      '/knowledge/documents/upload',
      body,
      {
        timeout: 330_000,
        onUploadProgress: (progress) => {
          if (progress.total) {
            onUploadProgress?.(
              Math.round((progress.loaded / progress.total) * 100),
            );
          }
        },
      },
    );
  },
  search(query: string, limit?: number) {
    return apiClient.post<KnowledgeSearchResponse>('/knowledge/search', {
      query,
      limit,
    });
  },
  answer(query: string, numberOfResults?: number) {
    return apiClient.post<KnowledgeAnswerResponse>(
      '/knowledge/answer',
      { query, number_of_results: numberOfResults },
      { timeout: 210_000 },
    );
  },
};
