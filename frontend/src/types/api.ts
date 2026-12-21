export type UserRole = 'admin' | 'support_agent';

export type TicketStatus =
  | 'open'
  | 'in_progress'
  | 'waiting'
  | 'resolved'
  | 'closed';

export type TicketPriority = 'low' | 'medium' | 'high' | 'urgent';
export type TicketSource = 'website' | 'email' | 'telegram' | 'manual';
export type DraftStatus = 'pending_approval' | 'approved' | 'rejected';
export type DocumentStatus = 'pending' | 'processing' | 'completed' | 'failed';

export interface AuthenticatedUser {
  id: number;
  full_name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
}

export interface Ticket {
  id: number;
  ticket_number: string;
  customer_id: number;
  assigned_user_id: number | null;
  subject: string;
  description: string;
  status: TicketStatus;
  priority: TicketPriority;
  source: TicketSource;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface TicketPage {
  items: Ticket[];
  total: number;
  limit: number;
  offset: number;
}

export interface TicketCreateRequest {
  customer_id: number;
  assigned_user_id?: number | null;
  subject: string;
  description: string;
  status: TicketStatus;
  priority: TicketPriority;
  source: TicketSource;
}

export interface TicketUpdateRequest {
  subject?: string;
  description?: string;
  assigned_user_id?: number | null;
  status?: TicketStatus;
  priority?: TicketPriority;
  source?: TicketSource;
}

export type TicketIntent =
  | 'general_inquiry'
  | 'complaint'
  | 'refund_request'
  | 'return_request'
  | 'order_status'
  | 'technical_support'
  | 'account_issue'
  | 'cancellation_request'
  | 'product_information'
  | 'other';

export type TicketCategory =
  | 'billing'
  | 'shipping'
  | 'product'
  | 'technical'
  | 'account'
  | 'returns'
  | 'general';

export type TicketSentiment = 'positive' | 'neutral' | 'negative' | 'mixed';
export type TicketUrgency = 'low' | 'medium' | 'high' | 'critical';

export interface ExtractedEntity {
  name: string;
  value: string;
}

export interface Classification {
  id: number;
  ticket_id: number;
  intent: TicketIntent;
  category: TicketCategory;
  sentiment: TicketSentiment;
  urgency: TicketUrgency;
  priority: TicketPriority;
  confidence: number;
  extracted_entities: ExtractedEntity[];
  reasoning_summary: string;
  suggested_action: string;
  model_name: string;
  prompt_version: string;
  created_at: string;
}

export interface ClassificationPage {
  items: Classification[];
  total: number;
  limit: number;
  offset: number;
}

export interface KnowledgeSource {
  document_id: number;
  document_name: string;
  original_filename: string | null;
  chunk_index: number;
  page_number: number | null;
  page_numbers: number[];
  score: number;
}

export interface ResponseDraft {
  id: number;
  ticket_id: number;
  response_text: string;
  status: DraftStatus;
  answerable: boolean;
  sources: KnowledgeSource[];
  generated_at: string;
  approved_at: string | null;
  rejected_at: string | null;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface DraftPage {
  items: ResponseDraft[];
  total: number;
  limit: number;
  offset: number;
}

export interface KnowledgeDocument {
  id: number;
  document_name: string;
  original_filename: string;
  file_type: 'pdf' | 'docx' | 'txt';
  file_size: number;
  ingestion_status: DocumentStatus;
  active_version: number | null;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocumentPage {
  items: KnowledgeDocument[];
  total: number;
  limit: number;
  offset: number;
}

export interface KnowledgeSearchResult {
  document_id: number;
  document_name: string;
  original_filename: string;
  chunk_index: number;
  text: string;
  score: number;
  page_number: number | null;
  page_numbers: number[];
  source_metadata: Record<string, unknown>;
}

export interface KnowledgeSearchResponse {
  query: string;
  number_of_results: number;
  results: KnowledgeSearchResult[];
}

export interface KnowledgeAnswerResponse {
  query: string;
  answer: string;
  answerable: boolean;
  number_of_results: number;
  sources: KnowledgeSource[];
}
